from fastapi import FastAPI
from contextlib import asynccontextmanager
import redis.asyncio as redis
from langchain_groq import ChatGroq
from twilio.rest import Client
from twilio.http.async_http_client import AsyncTwilioHttpClient
from piper import PiperVoice
# from pywhispercpp.model import Model
from faster_whisper import WhisperModel
import json

from config import TWILIO_MOBILE_NO, GROQ_API_KEY, BASE_URL, TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, PIPER_MODEL_PATH

cache = None
client = None
llm = None
voice = None
whisper_model = None

class TwilioClient(Client):
    def __init__(self, mobileno):
        http_client = AsyncTwilioHttpClient()
        super().__init__(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, http_client=http_client)
        self.fromno = mobileno

    async def make_call(self, to_mobileno, cache):
        call = await self.calls.create_async(from_=self.fromno, to=to_mobileno, url=f"https://{BASE_URL}/call/init")
        return call 


@asynccontextmanager
async def lifespan(app: FastAPI):
    global cache, client, llm, voice, whisper_model
    cache = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
    client = TwilioClient(TWILIO_MOBILE_NO)
    llm = ChatGroq(
        model = "openai/gpt-oss-120b",
        api_key=GROQ_API_KEY,
        temperature=0.7
    )
    voice = PiperVoice.load(PIPER_MODEL_PATH)
    whisper_model = WhisperModel("small", device="cpu", compute_type="int8")
    verified = await client.outgoing_caller_ids.list_async()
    base_list = [item.phone_number for item in verified]
    await cache.lpush("verified_numbers", json.dumps(base_list))
    yield
    await cache.aclose()
