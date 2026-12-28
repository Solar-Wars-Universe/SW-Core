# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
from typing import List

from dtos.pact_request import PactRequest
from repositories import pact_repo, pact_request_repo
from services import pact_service

ANSWERED_DAYS = 7
NOT_READY = "Requests to join pacts are not ready yet. Try again later."
ALREADY_ANSWERED = "This request has already been answered."


async def _get_pending(request_id: int) -> PactRequest:
    if not await pact_request_repo.is_ready():
        raise ValueError(NOT_READY)
    request = await pact_request_repo.get(request_id)
    if request is None:
        raise LookupError("Request not found.")
    if request.status != "pending":
        raise ValueError(ALREADY_ANSWERED)
    return request


async def list_requests(faction_id: int) -> List[PactRequest]:
    if not await pact_request_repo.is_ready():
        return []
    return await pact_request_repo.list_for_faction(faction_id, ANSWERED_DAYS)


async def request_join(pact_id: int, faction_id: int) -> PactRequest:
    if not await pact_request_repo.is_ready():
        raise ValueError(NOT_READY)
    if not await pact_service.get_pact(pact_id):
        raise LookupError("Pact not found.")
    if await pact_service.is_pact_member(pact_id, faction_id):
        raise ValueError("Faction is already a member of this pact.")
    request_id = await pact_request_repo.create(pact_id, faction_id)
    if request_id is None:
        raise ValueError("You have already asked to join this pact.")
    return await pact_request_repo.get(request_id)


async def withdraw_request(request_id: int, faction_id: int) -> None:
    request = await _get_pending(request_id)
    if request.faction_id != faction_id:
        raise PermissionError("Only the nation that asked can withdraw this request.")
    if not await pact_request_repo.close(request_id, "withdrawn"):
        raise ValueError(ALREADY_ANSWERED)


async def deny_request(request_id: int, leader_faction_id: int) -> PactRequest:
    request = await _get_pending(request_id)
    _require_leader(request, leader_faction_id)
    if not await pact_request_repo.close(request_id, "denied"):
        raise ValueError(ALREADY_ANSWERED)
    return request


async def accept_request(request_id: int, leader_faction_id: int, confirm_removals: bool = False) -> dict:
    """Without confirm_removals, nothing happens if members would have to go; the answer names them."""
    request = await _get_pending(request_id)
    _require_leader(request, leader_faction_id)
    at_risk: List[int] = []
    if request.pact_type == pact_service.INTELLIGENCE_SHARING_PACT_TYPE:
        preview = await pact_service.preview_intelligence_sharing_join(request.pact_id, request.faction_id)
        at_risk = [faction_id for faction_id in preview["at_risk_faction_ids"] if faction_id != leader_faction_id]
        if len(at_risk) < len(preview["at_risk_faction_ids"]):
            raise ValueError("You cannot afford another member in this pact.")
        if at_risk and not confirm_removals:
            return {"joined": False, "request": request, "at_risk_faction_ids": at_risk}
    else:
        await pact_service.require_affordable_member(request.leader_id, request.pact_type)
    if not await pact_request_repo.approve(request_id, at_risk):
        raise ValueError(ALREADY_ANSWERED)
    return {
        "joined": True,
        "request": request,
        "at_risk_faction_ids": at_risk,
        "member_count": await pact_repo.get_pact_member_count(request.pact_id),
    }


def _require_leader(request: PactRequest, faction_id: int) -> None:
    if request.leader_id != faction_id:
        raise PermissionError("Only the pact leader can answer this request.")
