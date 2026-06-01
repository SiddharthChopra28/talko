from pydantic import BaseModel

class CallRequest(BaseModel):
    agent_persona: str
    objective: str
    to_number: str
    target_name: str
    constraints: str
    opening_msg: str | None = None
    