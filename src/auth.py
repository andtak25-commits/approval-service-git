from typing import List, Optional
from fastapi import Header, HTTPException, Request, status

class AuthenticatedUser:
    def __init__(self, user_id: str, workspace_id: str, actions: List[str]):
        self.user_id = user_id
        self.workspace_id = workspace_id
        self.actions = actions

    def has_permission(self, action: str) -> bool:
        return action in self.actions


class PermissionChecker:
    def __init__(self, required_action: str):
        self.required_action = required_action

    def __call__(
        self,
        request: Request,
        x_user_id: Optional[str] = Header(None, alias="X-User-Id"),
        x_workspace_id: Optional[str] = Header(None, alias="X-Workspace-Id"),
        x_user_actions: Optional[str] = Header(None, alias="X-User-Actions"),
    ) -> AuthenticatedUser:
        # Validate authentication headers
        if not x_user_id or not x_user_id.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing or empty X-User-Id header"
            )
        
        if not x_workspace_id or not x_workspace_id.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing or empty X-Workspace-Id header"
            )
            
        # Parse actions/permissions
        actions = []
        if x_user_actions:
            actions = [a.strip() for a in x_user_actions.split(",") if a.strip()]

        user = AuthenticatedUser(
            user_id=x_user_id.strip(),
            workspace_id=x_workspace_id.strip(),
            actions=actions
        )

        # Enforce Workspace Isolation
        # Verify if workspace_id in path matches X-Workspace-Id in header
        # In FastAPI, we can inspect path parameters from request.path_params
        path_workspace_id = request.path_params.get("workspace_id")
        if path_workspace_id and path_workspace_id != user.workspace_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Workspace isolation violation: X-Workspace-Id header does not match path workspace_id"
            )

        # Enforce action permission
        if not user.has_permission(self.required_action):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User does not have the required permission: {self.required_action}"
            )

        return user
