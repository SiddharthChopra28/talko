import numpy as np
import lifespan
import threading

whisper_lock = threading.Lock()


def stt(chunk):
    
    with whisper_lock:
        segments, info = lifespan.whisper_model.transcribe(
            chunk,
            beam_size=1,
            language="en"   
        )
        
    text = "".join(s.text for s in segments).strip()

    return text

