import asyncio
import motor.motor_asyncio

# Global client setup
client = motor.motor_asyncio.AsyncIOMotorClient("mongodb://localhost:27017")
db = client["video_metadata_db"]
youtube_video_info_collection = db["video_metadata"]


async def insert_data(document):
    result = await youtube_video_info_collection.insert_one(document)
    print(f"Result: {result.inserted_id}")
    return result.inserted_id


async def find_data(query):
    return await youtube_video_info_collection.find_one(query)


async def find_missing_urls(urls):
    # Guard clause to ensure consistent return types
    if not urls:
        return [], set(), {}

    query = {"url": {"$in": urls}}

    found_urls = set()
    found_documents = {}

    # Query the database ONLY ONCE.
    # Use {"_id": 0} in the projection to exclude the ObjectId right at the database level.
    async for video in youtube_video_info_collection.find(query, {"_id": 0}):
        url = video.get("url")
        if url:
            found_urls.add(url)
            found_documents[url] = video

    # Calculate URLs that were requested but not found in the DB
    missing_urls = list(set(urls) - found_urls)

    return missing_urls, found_urls, found_documents


async def main():
    # It is standard practice to wrap your test execution in an async main function

    # Note: I changed "video_url" to "url" to match the logic in find_missing_urls
    await insert_data({"url": "https://www.youtube.com/", "title": "Example Video"})

    data = await find_data({"url": "https://www.youtube.com/"})
    print(f"Found single document: {data}")

    # Test the bulk URL finder
    test_urls = ["https://www.youtube.com/", "missing_url_1", "missing_url_2"]
    missing, found, docs = await find_missing_urls(test_urls)

    print(f"\nMissing URLs: {missing}")
    print(f"Found URLs: {found}")
    print(f"Found Documents: {docs}")


if __name__ == "__main__":
    # Modern Python execution for asyncio
    asyncio.run(main())
