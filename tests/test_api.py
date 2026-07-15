import pytest
from fastapi import status

# Helper headers
def get_auth_headers(user_id="usr_1", workspace_id="ws_1", actions="approval:read,approval:create,approval:decide,approval:cancel"):
    return {
        "X-User-Id": user_id,
        "X-Workspace-Id": workspace_id,
        "X-User-Actions": actions
    }

# 1. Health and Readiness Tests
def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"status": "ok"}


def test_readiness_check(client):
    response = client.get("/ready")
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"status": "ready"}


# 2. Authentication and Authorization Tests
def test_auth_missing_headers(client):
    # Attempt to create request without any headers
    response = client.post("/api/v1/workspaces/ws_1/approval-requests", json={})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert "X-User-Id" in response.json()["detail"]


def test_auth_workspace_isolation_mismatch(client):
    # Header workspace ws_2 doesn't match path workspace ws_1
    headers = get_auth_headers(workspace_id="ws_2")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_1",
        "title": "Draft 1",
        "reviewerUserIds": ["usr_2"]
    }
    response = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers)
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "Workspace isolation violation" in response.json()["detail"]


def test_auth_missing_required_permission(client):
    # User has read-only permission, but tries to create
    headers = get_auth_headers(actions="approval:read")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_1",
        "title": "Draft 1",
        "reviewerUserIds": ["usr_2"]
    }
    response = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers)
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "permission" in response.json()["detail"]


# 3. Create Approval Request Tests
def test_create_approval_request_success(client):
    headers = get_auth_headers(user_id="creator_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_100",
        "title": "Instagram Reels draft",
        "description": "Please review this carefully",
        "reviewerUserIds": ["usr_1", "usr_2"]
    }
    response = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers)
    assert response.status_code == status.HTTP_201_CREATED
    
    data = response.json()
    assert data["id"].startswith("req_") or len(data["id"]) > 10
    assert data["workspaceId"] == "ws_1"
    assert data["sourceType"] == "publication"
    assert data["sourceId"] == "pub_100"
    assert data["title"] == "Instagram Reels draft"
    assert data["description"] == "Please review this carefully"
    assert data["status"] == "pending"
    assert data["createdBy"] == "creator_1"
    assert data["reviewerUserIds"] == ["usr_1", "usr_2"]
    
    # Audit trail validation
    assert len(data["history"]) == 1
    assert data["history"][0]["action"] == "create"
    assert data["history"][0]["userId"] == "creator_1"
    assert data["history"][0]["toStatus"] == "pending"


def test_create_duplicate_active_request_conflict(client):
    headers = get_auth_headers()
    payload = {
        "sourceType": "scenario",
        "sourceId": "scen_abc",
        "title": "Scenario draft",
        "reviewerUserIds": ["usr_1"]
    }
    
    # First request succeeds
    response1 = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers)
    assert response1.status_code == status.HTTP_201_CREATED
    
    # Second request fails due to active pending request for the same source
    response2 = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers)
    assert response2.status_code == status.HTTP_409_CONFLICT
    assert "active (pending) approval request already exists" in response2.json()["detail"]


# 4. Get and List Approval Request Tests
def test_get_and_list_approval_requests(client):
    headers = get_auth_headers()
    payload1 = {
        "sourceType": "publication",
        "sourceId": "pub_10",
        "title": "Publication 10",
        "reviewerUserIds": ["usr_1"]
    }
    payload2 = {
        "sourceType": "edit",
        "sourceId": "edit_20",
        "title": "Edit 20",
        "reviewerUserIds": ["usr_2"]
    }
    
    # Create two requests
    r1 = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload1, headers=headers).json()
    r2 = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload2, headers=headers).json()
    
    # List requests
    response = client.get("/api/v1/workspaces/ws_1/approval-requests", headers=headers)
    assert response.status_code == status.HTTP_200_OK
    list_data = response.json()
    assert len(list_data) == 2
    assert any(x["id"] == r1["id"] for x in list_data)
    assert any(x["id"] == r2["id"] for x in list_data)
    
    # Get individual request
    response_single = client.get(f"/api/v1/workspaces/ws_1/approval-requests/{r1['id']}", headers=headers)
    assert response_single.status_code == status.HTTP_200_OK
    assert response_single.json()["title"] == "Publication 10"


def test_get_request_workspace_isolation_not_found(client):
    # Create a request in ws_1
    headers1 = get_auth_headers(workspace_id="ws_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_777",
        "title": "Secret publication",
        "reviewerUserIds": ["usr_1"]
    }
    request = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers1).json()
    
    # Attempt to read this request ID using ws_2 credentials
    headers2 = get_auth_headers(workspace_id="ws_2")
    # This must return 404 Not Found so ws_2 cannot even discover that request ID exists in ws_1
    response = client.get(f"/api/v1/workspaces/ws_2/approval-requests/{request['id']}", headers=headers2)
    assert response.status_code == status.HTTP_404_NOT_FOUND


# 5. Approve Scenarios
def test_approve_request_success(client):
    headers_creator = get_auth_headers(user_id="creator_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_ok",
        "title": "Good Draft",
        "reviewerUserIds": ["usr_reviewer_1", "usr_reviewer_2"]
    }
    request = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers_creator).json()
    
    # Approve using reviewer 1
    headers_reviewer = get_auth_headers(user_id="usr_reviewer_1", actions="approval:decide")
    approve_payload = {"comment": "Excellent work, approved!"}
    
    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/approve",
        json=approve_payload,
        headers=headers_reviewer
    )
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "approved"
    assert data["comment"] == "Excellent work, approved!"
    assert data["decidedBy"] == "usr_reviewer_1"
    assert data["decidedAt"] is not None
    
    # Audit trail validation
    assert len(data["history"]) == 2
    assert data["history"][1]["action"] == "approve"
    assert data["history"][1]["userId"] == "usr_reviewer_1"
    assert data["history"][1]["toStatus"] == "approved"
    assert data["history"][1]["details"] == "Excellent work, approved!"


def test_approve_request_unauthorized_user(client):
    headers_creator = get_auth_headers(user_id="creator_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_unauth",
        "title": "Good Draft",
        "reviewerUserIds": ["usr_reviewer_1"]
    }
    request = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers_creator).json()
    
    # Try to approve using a user who is NOT a designated reviewer
    headers_other = get_auth_headers(user_id="usr_random_person", actions="approval:decide")
    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/approve",
        json={"comment": "Hacking approval"},
        headers=headers_other
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "User is not a designated reviewer" in response.json()["detail"]


# 6. Reject Scenarios
def test_reject_request_success(client):
    headers_creator = get_auth_headers(user_id="creator_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_bad",
        "title": "Bad Draft",
        "reviewerUserIds": ["usr_reviewer_1"]
    }
    request = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers_creator).json()
    
    # Reject using reviewer
    headers_reviewer = get_auth_headers(user_id="usr_reviewer_1", actions="approval:decide")
    reject_payload = {"reason": "Brand tone is wrong"}
    
    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/reject",
        json=reject_payload,
        headers=headers_reviewer
    )
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "rejected"
    assert data["reason"] == "Brand tone is wrong"
    assert data["decidedBy"] == "usr_reviewer_1"
    
    # Audit trail validation
    assert len(data["history"]) == 2
    assert data["history"][1]["action"] == "reject"
    assert data["history"][1]["details"] == "Brand tone is wrong"


# 7. Cancel Scenarios
def test_cancel_request_by_creator_success(client):
    headers_creator = get_auth_headers(user_id="creator_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_cancel",
        "title": "Draft to Cancel",
        "reviewerUserIds": ["usr_reviewer_1"]
    }
    request = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers_creator).json()
    
    # Cancel by creator (creator has approval:cancel permission)
    cancel_payload = {"reason": "Draft was removed"}
    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/cancel",
        json=cancel_payload,
        headers=headers_creator
    )
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "cancelled"
    assert data["reason"] == "Draft was removed"
    assert data["decidedBy"] == "creator_1"


def test_cancel_request_by_non_creator_forbidden(client):
    headers_creator = get_auth_headers(user_id="creator_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_cancel_fail",
        "title": "Draft to Cancel",
        "reviewerUserIds": ["usr_reviewer_1"]
    }
    request = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers_creator).json()
    
    # Attempt to cancel by random user (even with approval:cancel permission)
    headers_other = get_auth_headers(user_id="usr_random_person", actions="approval:cancel")
    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/cancel",
        json={"reason": "Malicious cancel"},
        headers=headers_other
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "Only the creator or a designated reviewer" in response.json()["detail"]


# 8. Transition Rules
def test_cannot_transition_from_final_state(client):
    headers_creator = get_auth_headers(user_id="creator_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_final_state",
        "title": "Status Lock test",
        "reviewerUserIds": ["usr_reviewer_1"]
    }
    request = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers_creator).json()
    
    # 1. Reject request
    headers_reviewer = get_auth_headers(user_id="usr_reviewer_1", actions="approval:decide")
    client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/reject",
        json={"reason": "Initial rejection"},
        headers=headers_reviewer
    )
    
    # 2. Try to approve the already rejected request
    # This must fail because the status is in a final state
    response_approve = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/approve",
        json={"comment": "No wait, I changed my mind, approved!"},
        headers=headers_reviewer
    )
    assert response_approve.status_code == status.HTTP_400_BAD_REQUEST
    assert "Cannot approve request in final state" in response_approve.json()["detail"]


# 9. Idempotency Key Tests
def test_idempotency_key_create_replay(client):
    headers = get_auth_headers()
    headers["Idempotency-Key"] = "idemp_create_123"
    
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_idemp",
        "title": "Idempotent Creation",
        "reviewerUserIds": ["usr_reviewer_1"]
    }
    
    # First request
    response1 = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers)
    assert response1.status_code == status.HTTP_201_CREATED
    data1 = response1.json()
    
    # Replay request
    response2 = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers)
    assert response2.status_code == status.HTTP_201_CREATED
    data2 = response2.json()
    
    # Ensure they are identical and X-Cache-Lookup header is present
    assert response2.headers.get("X-Cache-Lookup") == "HIT"
    assert data1["id"] == data2["id"]
    assert data1["title"] == data2["title"]
    
    # Ensure ONLY ONE request actually exists in the workspace list (no duplicates created)
    list_response = client.get("/api/v1/workspaces/ws_1/approval-requests", headers=headers)
    assert len(list_response.json()) == 1


def test_idempotency_key_decision_replay(client):
    headers_creator = get_auth_headers(user_id="creator_1")
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_idemp_decide",
        "title": "Idempotent Decisions",
        "reviewerUserIds": ["usr_reviewer_1"]
    }
    request = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers_creator).json()
    
    headers_reviewer = get_auth_headers(user_id="usr_reviewer_1", actions="approval:decide")
    headers_reviewer["Idempotency-Key"] = "idemp_approve_123"
    
    # First approve request
    response1 = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/approve",
        json={"comment": "Looks clean!"},
        headers=headers_reviewer
    )
    assert response1.status_code == status.HTTP_200_OK
    data1 = response1.json()
    
    # Replay approve request (which would fail standard transition rules if not protected by idempotency)
    response2 = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request['id']}/approve",
        json={"comment": "Looks clean!"},
        headers=headers_reviewer
    )
    assert response2.status_code == status.HTTP_200_OK
    data2 = response2.json()
    
    assert response2.headers.get("X-Cache-Lookup") == "HIT"
    assert data1["status"] == data2["status"] == "approved"
    assert data1["comment"] == data2["comment"] == "Looks clean!"
