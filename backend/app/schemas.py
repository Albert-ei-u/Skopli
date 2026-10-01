from pydantic import BaseModel, Field
from typing import List, Literal, Optional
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
    created_at: Optional[str] = None
    sender: Optional[str] = None
    body: Optional[str] = None
    client_id: Optional[str] = None
    scope_verdict: Optional[str] = None
    scope_reason: Optional[str] = None
    contract_ref: Optional[str] = None
    est_hours: Optional[float] = None
    est_amount: Optional[float] = None

class ClientIn(BaseModel):
    client_id: Optional[str] = None
    name: str = Field(min_length=1, max_length=120)
    contact_emails: str = Field(default="", max_length=1000)
    pricing_model: Literal["fixed", "retainer", "hourly"] = "fixed"
    hourly_rate: float = Field(default=0, ge=0)
    project_fee: float = Field(default=0, ge=0)
    revisions_included: int = Field(default=0, ge=0)
    revisions_used: int = Field(default=0, ge=0)
    deliverables: str = Field(default="", max_length=10000)
    exclusions: str = Field(default="", max_length=10000)
    notes: str = Field(default="", max_length=5000)

class DeliverableLogEntry(BaseModel):
    entry_id: str
    client_name: str
    description: str
    hours: float
    date_logged: str
    amount: Optional[float] = None
    kind: Optional[str] = "work"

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
