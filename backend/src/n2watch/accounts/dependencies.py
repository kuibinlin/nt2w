"""The objects `create_app` keeps for the account routes, as FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends, Request

from n2watch.accounts.passwords import PasswordHasher
from n2watch.core.sliding_window import SlidingWindowLimit


def _password_hasher(request: Request) -> PasswordHasher:
    hasher: PasswordHasher = request.app.state.password_hasher
    return hasher


def _login_attempts(request: Request) -> SlidingWindowLimit:
    attempts: SlidingWindowLimit = request.app.state.login_attempts
    return attempts


def _registration_attempts(request: Request) -> SlidingWindowLimit:
    attempts: SlidingWindowLimit = request.app.state.registration_attempts
    return attempts


Passwords = Annotated[PasswordHasher, Depends(_password_hasher)]

SignInAttempts = Annotated[SlidingWindowLimit, Depends(_login_attempts)]
"""Attempts per username at proving a password: signing in, or changing it."""

RegistrationAttempts = Annotated[SlidingWindowLimit, Depends(_registration_attempts)]
"""Requests for an account, from everyone together, counted under one key."""
