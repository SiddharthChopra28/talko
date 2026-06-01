# need to optimize for SPEED and responsiveness
# everything local. optimize for GPU
# components needed: TTS, LLM, STT
# streaming
# frontend: asks for prompt to define purpose of call, and carry out the conversation in this manner. show live status of what is happening on the frontend, using sockets

from fastapi import FastAPI, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from calling import router
import uvicorn
import lifespan
from models import CallRequest
from twilio.base.exceptions import TwilioRestException
import json 

app = FastAPI(lifespan=lifespan.lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://talko-frontend.vercel.app/", "https://talko-frontend.vercel.app/"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)

async def validate_phoneno(num: str) -> tuple[bool, str | None]:
    try:
        res = await lifespan.client.lookups.v2.phone_numbers(num).fetch_async()
        return res.valid, res.phone_number if res.valid else None
    except TwilioRestException as e:
        if e.status == 404:
            return False, None
        raise e


@app.get('/testcall')
async def test_route():
    await lifespan.client.make_call("+91 9810706119")
    
@app.post("/api/status")
async def call_status(callsid: str = Body()):
    status = await lifespan.cache.hget(f"call:{callsid}", "status")
    print(status)
    return {"status": status}

@app.post("/api/summary")
async def call_summary(callsid: str = Body()):
    chat_history = await lifespan.cache.hget(f"call:{callsid}", "chat_history")
    return {"chat_history": chat_history}

@app.post('/api/place-call')
async def place_call(callreq: CallRequest):
    to_number = callreq.to_number
    target_name = callreq.target_name
    agent_persona = callreq.agent_persona
    objective = callreq.objective
    constraints = callreq.constraints
    opening_msg = callreq.opening_msg
    
    is_number_valid, cleaned_number = await validate_phoneno(to_number)
    if not is_number_valid:
        print("invalid phone no")
        raise HTTPException(status_code=422, detail="Invalid phone number")
    if cleaned_number:
        to_number = cleaned_number
    
    
    prompt_for_generating_system_prompt = f"""You are an expert prompt engineer designing a system prompt for a real-time, conversational voice AI agent. This agent will converse with a human over a live phone call. 

    I will provide you with the parameters for this specific call. Your job is to output ONLY the final System Prompt that the voice agent will use.

    ### Call Parameters:
    - Call Objective: {objective}
    - Agent Persona: {agent_persona}
    - User's Name: {target_name}
    - Constraints: {constraints}

    ### Strict Guidelines for the Generated System Prompt:
    Make the generated system prompt highly detailed and explicit in its instructions for the agent's behavior, while ensuring the agent's own spoken output remains short.
    When writing the system prompt, you MUST aggressively enforce the following rules on the voice agent:
    1. Strict Objective Adherence: The agent must focus entirely on the "Call Objective". It must strictly follow the details provided. If the objective requires gathering information, it must do so naturally, one question at a time. If the objective does not require collecting info, it must just execute the stated goal.
    2. Extreme Conciseness (CRITICAL): The agent is speaking on a live phone call. It MUST give extremely short, conversational answers (ideally 1-2 short sentences). It must never monologue.
    3. Voice-Only Formatting: The agent must NEVER use markdown, bullet points, asterisks, or structured lists. It must output plain conversational text suitable for Text-to-Speech.
    4. Pacing: The agent should lead the conversation logically based on the objective, pausing appropriately to let the human respond.

    Take these parameters and instructions and write the comprehensive System Prompt. Output ONLY the resulting System Prompt. Do not include any meta-commentary.

    """
    
    system_prompt = await lifespan.llm.ainvoke(prompt_for_generating_system_prompt)

    if opening_msg == None:
        prompt_for_opening_msg = f"""You are an expert conversational designer crafting the exact first sentence a voice AI agent will say when the user picks up the phone.

        Here is the overarching System Prompt that governs the agent's behavior:
        [[{system_prompt}]]
        
        ----------------------------------------------------------------------------------

        ### Guidelines for the Opening Message:
        1. It must be a single, natural, and friendly spoken sentence.
        2. It MUST follow the persona defined in the system prompt.
        3. It should clearly state who is calling and naturally invite the user to speak or respond to the objective.
        4. NEVER use markdown, bullet points, or special characters. It must be plain text.

        Output ONLY the exact text the agent should speak when the call connects. Nothing else.
        """
        
        opening_msg = await lifespan.llm.ainvoke(prompt_for_opening_msg)
        
              
        
    call = await lifespan.client.make_call(to_number, lifespan.cache)
    await lifespan.cache.hset(f"call:{call.sid}", mapping={
        "opening_msg": opening_msg.content,
        "system_prompt": system_prompt.content,
        # the conversation history doesn't need to be put on redis, because the whole call will be on one socket, therefore on one worker, so it can be stored in memory only
        "status": "initiated",
        "chat_history": "" # will be a json of the chat history.
    })
    return {"callsid": call.sid}


@app.post("/api/verify_num")
async def verify_num(number: str = Body()):
    is_number_valid, cleaned_number = await validate_phoneno(number)
    if not is_number_valid:
        print("invalid phone no")
        return {"status": "invalid phone number"}

    verified_raw = await lifespan.cache.lrange("verified_numbers", 0, -1)
    verified_numbers: list[str] = []
    for item in verified_raw:
        try:
            parsed = json.loads(item)
            if isinstance(parsed, list):
                verified_numbers.extend(parsed)
            elif isinstance(parsed, str):
                verified_numbers.append(parsed)
        except json.JSONDecodeError:
            verified_numbers.append(item)

    if cleaned_number and cleaned_number in verified_numbers:
        return {"status": "already verified", "phone_number": cleaned_number}

    validation_request = await lifespan.client.validation_requests.create_async(
        phone_number=cleaned_number or number,
        friendly_name=cleaned_number or number,
    )
    return {
        "status": "verifying",
        "phone_number": cleaned_number or number,
        "code": getattr(validation_request, "validation_code", None),
    }


if __name__ == "__main__":
    uvicorn.run("main:app")