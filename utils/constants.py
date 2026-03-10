import os
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("TOKEN")
API_ID = os.getenv("API_ID")
API_HASH = os.getenv("API_HASH")
CLIENT_ID = os.getenv("CLIENT_ID")
YOUTUBE_DOWNLOAD_LLM_API = os.getenv("YOUTUBE_DOWNLOAD_LLM_API")
OPEN_AI_API_KEY = os.getenv("OPEN_AI_API_KEY")
VIDEO_DATA_DOWNLOAD_API_URL = os.getenv("VIDEO_DATA_DOWNLOAD_API_URL")
WEBSOCKET_URL = os.getenv("WEBSOCKET_URL")
