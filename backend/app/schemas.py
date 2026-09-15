from pydantic import BaseModel, Field
from typing import List, Optional
from enum import Enum

class RequestType(str, Enum):
    scope_change = "scope_change"
    new_task = "new_task"
    question = "question"
    scheduling = "scheduling"
    payment = "payment"

class RequestStatus(str, Enum):
    open = "open"
    drafted = "drafted"
    needs_human = "needs_human"
    resolved = "resolved"

class RequestItem(BaseModel):
    request_id: str
    client_name: str
    source_email_id: str
    summary: str
    type: RequestType
    status: RequestStatus = RequestStatus.open
    urgency: Optional[str] = "normal"

class DeliverableLogEntry(BaseModel):
    entry_id: str
    client_name: str
    description: str
    hours: float
    date_logged: str

class DraftInvoice(BaseModel):
    invoice_id: str
    client_name: str
    line_items: List[DeliverableLogEntry]
    total_amount: float
    status: str = "draft"

class EscalationFlag(BaseModel):
    flag_id: str
    related_request_id: str
    reason: str
    human_prompt: str
    resolved: bool = False
    urgency: Optional[str] = "normal"
    email_summary: Optional[str] = None

class UserSignup(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)
    name: str = Field(min_length=1, max_length=120)

class UserLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

class UserResponse(BaseModel):
    user_id: str
    email: str
    name: str

class AuthResponse(BaseModel):
    token: Optional[str] = None
    user: UserResponse

class ConnectEmail(BaseModel):
    email_address: str
    app_password: str
