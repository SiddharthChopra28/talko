import lifespan
import base64
import audioop

async def tts(sentence: str):
    audio_state = None
    for chunk in lifespan.voice.synthesize(sentence):
        raw_pcm_bytes = chunk.audio_int16_bytes
        model_rate = chunk.sample_rate
        pcm_8k, audio_state = audioop.ratecv(
                raw_pcm_bytes, 2, 1, model_rate, 8000, audio_state
            )
        ulaw_bytes = audioop.lin2ulaw(pcm_8k, 2)
        
        yield base64.b64encode(ulaw_bytes).decode('utf-8')
        
        