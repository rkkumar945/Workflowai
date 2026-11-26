"""Pydantic request models (validation layer)."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

Urgency = Literal["low", "medium", "high"]
LeadStatus = Literal["new", "contacted", "qualified", "won", "lost"]
ReminderStatus = Literal["pending", "done", "dismissed"]
Channel = Literal["web", "whatsapp", "phone", "email", "walk-in"]


class BusinessIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    business_type: str = Field("", max_length=80)
    description: str = Field("", max_length=1500)
    phone: str = Field("", max_length=40)
    email: str = Field("", max_length=120)
    address: str = Field("", max_length=300)
    working_hours: str = Field("", max_length=200)
    services: str = Field("", max_length=1000)
    tone: str = Field("friendly and professional", max_length=120)


class FAQIn(BaseModel):
    question: str = Field(min_length=3, max_length=300)
    answer: str = Field(min_length=1, max_length=1500)
    keywords: str = Field("", max_length=300)


class EnquiryIn(BaseModel):
    message: str = Field(min_length=3, max_length=2000)
    customer_name: str = Field("", max_length=80)
    channel: Channel = "web"


class LeadIn(BaseModel):
    name: str = Field("", max_length=120)
    contact: str = Field("", max_length=120)
    requirement: str = Field(min_length=1, max_length=1000)
    urgency: Urgency = "low"
    status: LeadStatus = "new"
    notes: str = Field("", max_length=2000)


class LeadUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    contact: Optional[str] = Field(None, max_length=120)
    requirement: Optional[str] = Field(None, max_length=1000)
    urgency: Optional[Urgency] = None
    status: Optional[LeadStatus] = None
    notes: Optional[str] = Field(None, max_length=2000)


class ReminderIn(BaseModel):
    lead_id: Optional[int] = None
    title: str = Field(min_length=1, max_length=200)
    notes: str = Field("", max_length=1000)
    due_at: str = Field(min_length=10, max_length=40)


class ReminderUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    notes: Optional[str] = Field(None, max_length=1000)
    due_at: Optional[str] = Field(None, min_length=10, max_length=40)
    status: Optional[ReminderStatus] = None