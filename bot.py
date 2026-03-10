import os
import uvloop
import json
from pyrogram import Client, filters, enums
from utils.constants import TOKEN, API_ID, API_HASH, CLIENT_ID, VIDEO_DATA_DOWNLOAD_API_URL, WEBSOCKET_URL
from utils.helpers import fetch_text_data, fetch_binary_data
import logging
from datetime import datetime
import asyncio
import websockets
import re
from urllib.parse import urlparse, parse_qs
import aiofiles
from subtitles_rag import ask_video_question
from database.mongo_db import insert_data, find_data
from subtitles_vectordb_store import store_text_to_chroma
from llm.summarization import subtitles_summarize

uvloop.install()

app = Client(
    CLIENT_ID, api_id=API_ID, api_hash=API_HASH, bot_token=TOKEN, in_memory=True
)
logger = logging.getLogger(__name__)


async def bounded_download(semaphore, client, message, url):
    async with semaphore:
        # Pass the URL directly as an argument instead of mutating message.command
        await process_download_request(
            client, message, f"{VIDEO_DATA_DOWNLOAD_API_URL}/download", url
        )


async def get_video_download_progress(current, total, status_message, state):
    percentage = current * 100 / total
    current_step = int(percentage // 5)
    if current_step > state["last_step"]:
        state["last_step"] = current_step
        current_percent = current_step * 5
        logger.error(f"Load: {current_percent}%")
        if status_message:
            try:
                await status_message.edit_text(
                    f"📤 **Uploading video...**\nProgress: {current_percent}% ⏳"
                )
            except Exception:
                pass


def extract_clean_video_id(url: str) -> str:
    parsed_url = urlparse(url)
    if parsed_url.hostname in ["www.youtube.com", "youtube.com"]:
        if parsed_url.path == "/watch":
            qs = parse_qs(parsed_url.query)
            return qs.get("v", [None])[0]

    match = re.search(r"(?:v=|\/)([0-9A-Za-z_-]{11}).*", url)
    if match:
        return match.group(1)

    return None


async def return_saved_metadata(
    client, message, video_id, audio_id, subtitles_llm_text
):
    sent_msg = await client.send_video(
        chat_id=message.chat.id,
        video=video_id,
        supports_streaming=True,
    )
    await client.send_audio(chat_id=message.chat.id, audio=audio_id)

    await sent_msg.reply(
        text=subtitles_llm_text,
        parse_mode=enums.ParseMode.MARKDOWN,
        disable_web_page_preview=True,
        quote=True,
    )
    return


async def process_download_request(client, message, fetch_data_endpoint, url):
    # 1. get video ID and check if it already exists in database
    video_id = extract_clean_video_id(url)
    data = await find_data({"youtube_url_id": video_id})
    if data:
        await message.reply_text(
            "✅ This video has already been downloaded. Sending it again..."
        )
        await return_saved_metadata(
            client,
            message,
            data.get("video_file_id"),
            data.get("audio_file_id"),
            data.get("subtitles_llm_description"),
        )
        return

    if not video_id:
        await message.reply_text("❌ Invalid URL. Video ID not found.")
        return

    status_msg = await message.reply_text("🔗 Connecting to media download servers....")
    # 2. parallel start
    payload = {"url": url, "download_id": video_id}
    fetch_video_task = asyncio.create_task(
        fetch_binary_data(fetch_data_endpoint, {}, payload)
    )

    fetch_audio_task = asyncio.create_task(
        fetch_binary_data(f"{VIDEO_DATA_DOWNLOAD_API_URL}/download-audio/", {}, payload)
    )

    # 3. while video is downloading, download and process subtitles as well
    start_sub = datetime.now()
    subtitles_resp = await fetch_text_data(
        f"{VIDEO_DATA_DOWNLOAD_API_URL}/download-subtitles", {}, payload
    )
    logger.error(f"Time of subtitles fetch: {datetime.now() - start_sub}")

    subtitles_text = subtitles_resp.get("ua_resp") or subtitles_resp.get("en_resp")
    summary_task = None
    if subtitles_text:
        summary_task = asyncio.create_task(subtitles_summarize(subtitles_text))
        langchain_store_task = asyncio.create_task(
            asyncio.to_thread(store_text_to_chroma, subtitles_text, video_id)
        )
    # 4. connect to WEBSOCKET for downloading progress tracking
    ws_url = f"ws://{WEBSOCKET_URL}/ws/progress/{video_id}"
    state_ws = {"last_step": -1}
    connected = False
    start_vid = datetime.now()
    for attempt in range(5):
        try:
            async with websockets.connect(ws_url) as ws:
                connected = True
                # listen socket while background task (fetch_video_task) is not finished
                while not fetch_video_task.done() and not fetch_audio_task.done():
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        data = json.loads(msg)

                        status = data.get("status")
                        if status == "downloading":
                            total = data.get("total_bytes", 1)
                            downloaded = data.get("downloaded_bytes", 0)

                            percent = (downloaded / total) * 100
                            current_step = int(percent // 5)

                            if current_step > state_ws["last_step"]:
                                state_ws["last_step"] = current_step
                                await status_msg.edit_text(
                                    f"⬇️ **Downloading video to the server:** {percent:.1f}% ⏳"
                                )

                        elif status == "merging":
                            await status_msg.edit_text(
                                "⚙️ Merging video and audio..."
                            )
                            break

                    except asyncio.TimeoutError:
                        continue
                break

        except Exception as e:
            if attempt < 4:
                await asyncio.sleep(0.5)
            else:
                logger.error(f"WebSocket connection error: {e}")

    if not connected:
        await status_msg.edit_text("⏳ Video downloading processing ...")

    # 5. DOWNLOAD DATA INTO TELEGRAM
    resp, audio_resp = await asyncio.gather(fetch_video_task, fetch_audio_task)
    logger.error(f"Time of video fetch (wait overhead): {datetime.now() - start_vid}")

    if isinstance(resp, bytes):
        state = {"last_step": 0}

        file_path = f"{video_id}.mp4"
        audio_path = f"{video_id}.mp3"

        start = datetime.now()
        async with aiofiles.open(file_path, mode="wb") as f:
            await f.write(resp)
        async with aiofiles.open(audio_path, mode="wb") as f:
            await f.write(audio_resp)
        logger.error(f"Time of store: {datetime.now() - start}")

        start = datetime.now()
        logger.error(start)
        status_msg = await message.reply_text("⏳ Preparing to send the video...")

        try:
            start = datetime.now()
            sent_msg = await client.send_video(
                chat_id=message.chat.id,
                video=file_path,
                supports_streaming=True,
                progress=get_video_download_progress,  # Викликаємо нашу нову функцію
                progress_args=(status_msg, state),
            )
            logger.error(f"Time of upload: {datetime.now() - start}")

            await status_msg.edit_text("🎵 Audio sending...")
            sent_audio_msg = await client.send_audio(
                chat_id=message.chat.id, audio=audio_path
            )
        finally:
            for path in [file_path, audio_path]:
                if os.path.exists(path):
                    os.remove(path)

        subtitles_llm_text = ""
        if subtitles_text:
            start = datetime.now()
            logger.error(start)
            # logger.error('Start description generation {}')
            subtitles_llm_text = await summary_task
            await sent_msg.reply(
                text=subtitles_llm_text,
                parse_mode=enums.ParseMode.MARKDOWN,
                disable_web_page_preview=True,
                quote=True,
            )
            logger.error(f"time for description generation {datetime.now() - start}")

        await insert_data(
            {
                "youtube_url_id": video_id,
                "youtube_url": url,
                "video_file_id": sent_msg.video.file_id,
                "audio_file_id": sent_audio_msg.audio.file_id,
                "subtitles_description": subtitles_text,
                "subtitles_llm_description": subtitles_llm_text,
            }
        )
        if subtitles_text:
            await langchain_store_task


@app.on_message(filters.command("download_playlist_videos"))
async def download_playlist_videos(client, message):
    resp = await fetch_text_data(
        f"{VIDEO_DATA_DOWNLOAD_API_URL}/api/playlist/extract", {}, {"url": message.command[-1]}
    )
    video_urls = resp.get("video_urls", [])
    if not video_urls:
        await message.reply_text("❌ No videos found in this playlist.")
        return
    await message.reply_text(
        f"✅ Found {len(video_urls)} videos. Starting concurrent downloads..."
    )
    # 2. Set up the concurrency limit (Start with 3, adjust based on your server's RAM)
    max_concurrent_downloads = 3
    semaphore = asyncio.Semaphore(max_concurrent_downloads)
    # 3. Create a list to hold all our background tasks
    tasks = []
    for url in video_urls:
        # Schedule the task but don't 'await' it yet
        task = asyncio.create_task(bounded_download(semaphore, client, message, url))
        tasks.append(task)
    # 4. Run them all and wait for the entire playlist to finish
    results = await asyncio.gather(*tasks, return_exceptions=True)
    # Optional: Check for errors in the results
    errors = [res for res in results if isinstance(res, Exception)]
    if errors:
        await message.reply_text(
            f"⚠️ Playlist finished, but {len(errors)} videos failed to download."
        )
    else:
        await message.reply_text("🎉 All playlist videos downloaded successfully!")


@app.on_message(filters.command("download_specified_video"))
async def download_specified_video(client, message):
    await process_download_request(
        client,
        message,
        fetch_data_endpoint=f"{VIDEO_DATA_DOWNLOAD_API_URL}/download",
        url=message.command[-1],
    )


@app.on_message(filters.text & filters.reply)
async def handle_video_reply_question(client, message):
    replied_msg = message.reply_to_message
    if not replied_msg.from_user.is_self and not hasattr(replied_msg, "video"):
        return
    telegram_video_id = replied_msg.video.file_id
    data = await find_data({"video_file_id": telegram_video_id})
    if not data:
        await message.reply_text(
            "❌ Cannot find this video in the database. It may have been downloaded prior to the bot update."
        )
        return
    video_id = data.get("youtube_url_id")
    user_question = message.text
    status_msg = await message.reply_text("🔎 Analyzing video transcription...")
    try:
        answer = await asyncio.to_thread(ask_video_question, user_question, video_id)

        await status_msg.edit_text(f"💡 **Answer from video:**\n\n{answer}")
    except Exception as e:
        logger.error(f"Error on response generation: {e}")
        await status_msg.edit_text("❌ An error occurred while analyzing the video.")


@app.on_message(filters.command("start"))
async def start(client, message):
    menu_text = (
        "Please select an option:\n\n"
        "/download_specified_video - download specified video url related data (write video, audio, description after url to load just something special)\n\n"
        "/download_playlist_videos - download specified playlist url related data (write video, audio, description after url to load just something special)"
    )
    # Send the menu
    await message.reply_text(menu_text)

app.run()
