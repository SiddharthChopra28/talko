import json
import base64
from twilio.twiml.voice_response import VoiceResponse, Connect
from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import Response
import lifespan
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from tts import tts
from stt import stt
import audioop
import asyncio
import numpy as np
import soxr
from concurrent.futures import ThreadPoolExecutor

from config import BASE_URL

TWILIO_RATE = 8000
WHISPER_RATE = 16000
SILENCE_THRESHOLD = 280
SILENCE_DURATION_S = 1.2
CHUNK_FLOOR_S = 0.5
MAX_BUFFER_S = 15
MS_PER_PACKET = 20

SILENCE_CHUNKS = int(SILENCE_DURATION_S * 1000 / MS_PER_PACKET)  # 1.2s → 60
MAX_CHUNKS     = int(MAX_BUFFER_S       * 1000 / MS_PER_PACKET)  # 15s  → 750
FLOOR_CHUNKS   = int(CHUNK_FLOOR_S      * 1000 / MS_PER_PACKET)  # 0.5s → 25

router = APIRouter()
    
@router.post('/call/init')
async def call_init(req: Request):
    response = VoiceResponse()
    
    connect = Connect()
    connect.stream(url=f'wss://{BASE_URL}/call/stream')
    
    response.append(connect)

    return Response(content=str(response), media_type="application/xml")


async def respond(chunk, stream_sid, websocket, chat_history):
    loop = asyncio.get_event_loop()
    stt_executor = ThreadPoolExecutor(max_workers=1)
    prompt = await loop.run_in_executor(stt_executor, stt, chunk)

    if prompt in ["[BLANK_AUDIO]", " "] or len(prompt) == 1:
        print(prompt)
        print("dropped") 
        return None
    
    print("DECIPHERED SPEECH: ", prompt, sep=": ")
    chat_history.append(HumanMessage(content=prompt))
    
    try:
        buffer_copy = ""
        buffer = ""
        async for text_chunk in lifespan.llm.astream(chat_history):
            buffer += text_chunk.content
            buffer_copy += text_chunk.content
            fullstop_posn = buffer.rfind(".")
            exclamation_posn = buffer.rfind("!")
            question_posn = buffer.rfind("?")
            max_posn = max(fullstop_posn, exclamation_posn, question_posn)
            
            if max_posn > 0:
                sent = buffer[:max_posn+1]
                buffer = buffer[max_posn+1:]
                async for voice_chunk in tts(sent):
                    response_media = {
                        "event": "media",
                        "streamSid": stream_sid,
                        "media": {"payload": voice_chunk}
                    }

                    await websocket.send_text(json.dumps(response_media))
                    
        if buffer != "":
            async for voice_chunk in tts(buffer):
                response_media = {
                    "event": "media",
                    "streamSid": stream_sid,
                    "media": {"payload": voice_chunk}
                }

                await websocket.send_text(json.dumps(response_media))

        chat_history.append(AIMessage(content=buffer_copy))

    except RuntimeError as e:
        print(e)



@router.websocket("/call/stream")
async def stream_socket(websocket: WebSocket):
    await websocket.accept()
    stream_sid = None
    call_sid = None
    
    chat_history = []
    
    silence_count = 0
    pcm_buffer = []
    
    try:
        while True:
            message = await websocket.receive_text()
            data = json.loads(message)
            
            event_type = data['event']
            
            if event_type == 'connected':
                print("Media Stream Connected")
                
            elif event_type == 'start':
                stream_sid = data['start']['streamSid']
                call_sid = data['start']['callSid']
                await lifespan.cache.hset(f"call:{call_sid}", key="status", value="in-progress")
                opening_msg = await lifespan.cache.hget(f"call:{call_sid}", "opening_msg")
                system_prompt = await lifespan.cache.hget(f"call:{call_sid}", "system_prompt")
                chat_history.append(SystemMessage(content=system_prompt))
                chat_history.append(AIMessage(content=opening_msg))
                
                print(opening_msg)
                async for voice_chunk in tts(opening_msg):

                    response_media = {
                        "event": "media",
                        "streamSid": stream_sid,
                        "media": {"payload": voice_chunk}
                    }

                    await websocket.send_text(json.dumps(response_media))

                
            elif event_type == 'media':
                payload = data['media']['payload']
                audio_bytes = base64.b64decode(payload)
                    
                pcm_8k = audioop.ulaw2lin(audio_bytes, 2)
    
                audio_8k = np.frombuffer(pcm_8k, dtype=np.int16).astype(np.float32) / 32768.0
                audio_16k = soxr.resample(audio_8k, TWILIO_RATE, WHISPER_RATE)  # much higher quality

                rms = audioop.rms(pcm_8k, 2)
                
                if len(pcm_buffer) > 5:
                    pcm_buffer.append(audio_16k)
                else:
                    if rms>SILENCE_THRESHOLD:
                        pcm_buffer.append(audio_16k)

                if rms > SILENCE_THRESHOLD:
                    silence_count = 0  
                else:
                    silence_count += 1
            
                if (silence_count >= SILENCE_CHUNKS and len(pcm_buffer) > 15) or len(pcm_buffer) >= MAX_CHUNKS:
                    print("triggering")
                    chunk = np.concatenate(pcm_buffer)
                    pcm_buffer = []
                    silence_count = 0
                    
                    asyncio.create_task(respond(chunk, stream_sid, websocket, chat_history))
                

                elif silence_count >= SILENCE_CHUNKS and len(pcm_buffer) <15:
                    pcm_buffer = []
            
            elif event_type == 'stop':
                chat_history_list  = list(map(lambda x: x.dict(), chat_history))
                hist = json.dumps(chat_history_list)
                print(hist)
                await lifespan.cache.hset(f"call:{call_sid}", key="status", value="completed")
                await lifespan.cache.hset(f"call:{call_sid}", key="chat_history", value=hist)
                break
            
        
    except Exception as e:
        print(e)
        chat_history_list  = list(map(lambda x: x.dict(), chat_history))
        hist = json.dumps(chat_history_list)
        print(hist)
        await lifespan.cache.hset(f"call:{call_sid}", key="status", value="completed")
        await lifespan.cache.hset(f"call:{call_sid}", key="chat_history", value=hist)

 