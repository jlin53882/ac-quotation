# -*- coding: utf-8 -*-
"""
Pydantic 請求模型
=================
"""
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(..., min_length=6)
