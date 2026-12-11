from fastapi import APIRouter, HTTPException, Response, status

from src.auth.dependencies import CurrentPrincipal
from src.auth.service import _database_request, invite_enterprise_member
from .schemas import DepartmentCreate, DepartmentResponse, DepartmentUpdate, MemberInvite, MemberResponse, MemberUpdate

enterprise_router = APIRouter()


def require_admin(principal: dict) -> None:
    if principal["role"] != "admin":
        raise HTTPException(status_code=403, detail="Enterprise admin access required")


@enterprise_router.get("/departments", response_model=list[DepartmentResponse])
def list_departments(principal: CurrentPrincipal):
    if principal["role"] == "admin":
        return _database_request("GET", "departments", params={
            "select": "id,enterprise_id,name,slug", "enterprise_id": f"eq.{principal['enterprise_id']}",
            "order": "name.asc",
        })
    if not principal["department_ids"]:
        return []
    return _database_request("GET", "departments", params={
        "select": "id,enterprise_id,name,slug", "enterprise_id": f"eq.{principal['enterprise_id']}",
        "id": f"in.({','.join(principal['department_ids'])})", "order": "name.asc",
    })


@enterprise_router.post("/departments", response_model=DepartmentResponse,
                        status_code=status.HTTP_201_CREATED)
def create_department(body: DepartmentCreate, principal: CurrentPrincipal):
    require_admin(principal)
    rows = _database_request("POST", "departments", params={"select": "id,enterprise_id,name,slug"},
                             body={**body.model_dump(), "enterprise_id": principal["enterprise_id"]},
                             return_representation=True)
    return rows[0]


@enterprise_router.patch("/departments/{department_id}", response_model=DepartmentResponse)
def rename_department(department_id: str, body: DepartmentUpdate, principal: CurrentPrincipal):
    require_admin(principal)
    rows = _database_request("PATCH", "departments", params={
        "id": f"eq.{department_id}", "enterprise_id": f"eq.{principal['enterprise_id']}",
        "select": "id,enterprise_id,name,slug",
    }, body={"name": body.name}, return_representation=True)
    if not rows:
        raise HTTPException(status_code=404, detail="Department not found")
    return rows[0]


@enterprise_router.delete("/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(department_id: str, principal: CurrentPrincipal):
    require_admin(principal)
    dept_filter = {"department_id": f"eq.{department_id}", "enterprise_id": f"eq.{principal['enterprise_id']}"}
    grants = _database_request("GET", "department_members", params={**dept_filter, "select": "user_id", "limit": "1"})
    documents = _database_request("GET", "documents", params={
        **dept_filter, "select": "id", "limit": "1",
    })
    if grants or documents:
        raise HTTPException(status_code=409, detail="Remove department access and documents before deleting this department")
    rows = _database_request("DELETE", "departments", params={
        "id": f"eq.{department_id}", "enterprise_id": f"eq.{principal['enterprise_id']}",
    }, return_representation=True)
    if not rows:
        raise HTTPException(status_code=404, detail="Department not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@enterprise_router.get("/members", response_model=list[MemberResponse])
def list_members(principal: CurrentPrincipal):
    require_admin(principal)
    members = _database_request("GET", "enterprise_members", params={
        "select": "user_id,email,enterprise_id,role", "enterprise_id": f"eq.{principal['enterprise_id']}",
        "order": "created_at.asc",
    })
    grants = _database_request("GET", "department_members", params={
        "select": "user_id,department_id", "enterprise_id": f"eq.{principal['enterprise_id']}",
    })
    by_user: dict[str, list[str]] = {}
    for grant in grants:
        by_user.setdefault(grant["user_id"], []).append(grant["department_id"])
    return [MemberResponse(**member, department_ids=by_user.get(member["user_id"], []))
            for member in members]


@enterprise_router.post("/members", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
def invite_member(body: MemberInvite, principal: CurrentPrincipal):
    require_admin(principal)
    allowed = {row["id"] for row in _database_request("GET", "departments", params={
        "select": "id", "enterprise_id": f"eq.{principal['enterprise_id']}",
    })}
    if len(body.department_ids) != len(set(body.department_ids)) or not set(body.department_ids) <= allowed:
        raise HTTPException(status_code=422, detail="Department IDs must belong to this enterprise")
    return invite_enterprise_member(body.email, principal["enterprise_id"], body.department_ids)


@enterprise_router.put("/members/{user_id}/departments", response_model=MemberResponse)
def set_member_departments(user_id: str, body: MemberUpdate, principal: CurrentPrincipal):
    require_admin(principal)
    matches = _database_request("GET", "enterprise_members", params={
        "select": "user_id,email,enterprise_id,role", "enterprise_id": f"eq.{principal['enterprise_id']}",
        "user_id": f"eq.{user_id}", "limit": "1",
    })
    if not matches:
        raise HTTPException(status_code=404, detail="Enterprise member not found")
    allowed = set(row["id"] for row in _database_request("GET", "departments", params={
        "select": "id", "enterprise_id": f"eq.{principal['enterprise_id']}",
    }))
    if len(body.department_ids) != len(set(body.department_ids)) or not set(body.department_ids) <= allowed:
        raise HTTPException(status_code=422, detail="Department IDs must belong to this enterprise")
    _database_request("POST", "rpc/set_member_departments", body={
        "p_user_id": user_id, "p_enterprise_id": principal["enterprise_id"],
        "p_department_ids": body.department_ids,
    })
    return MemberResponse(**matches[0], department_ids=body.department_ids)
