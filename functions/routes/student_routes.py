from fastapi import APIRouter, HTTPException, Depends, Body
from models.schemas import ProfileUpdateSchema
from services.student_service import StudentService
from services.ecosystem_service import EcosystemService
from middleware.auth_middleware import require_authenticated_user

router = APIRouter(prefix="/students", tags=["Students"])

@router.get("/profile/me")
@router.get("/me")
def get_my_profile(user: dict = Depends(require_authenticated_user)):
    profile = StudentService.get_student_profile(user["uid"])
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile

@router.get("/profile/{uid}")
def get_student_profile(uid: str):
    profile = StudentService.get_student_profile(uid)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile

@router.get("/profile/spn/{spn}")
def get_student_profile_by_spn(spn: str):
    profile = StudentService.get_student_profile_by_spn(spn)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile

@router.put("/profile/me")
@router.put("/me")
def update_my_profile(schema: ProfileUpdateSchema, user: dict = Depends(require_authenticated_user)):
    return StudentService.update_profile(user["uid"], schema.dict(exclude_unset=True))


@router.get("/ecosystem-links")
def get_ecosystem_links(user: dict = Depends(require_authenticated_user)):
    return EcosystemService.get_links(user["uid"])


@router.post("/ecosystem-links/dpgnotes")
def link_dpgnotes_account(payload: dict = Body(...), user: dict = Depends(require_authenticated_user)):
    try:
        return EcosystemService.link_dpgnotes(user["uid"], payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/ecosystem-links/dpgnotes")
def unlink_dpgnotes_account(user: dict = Depends(require_authenticated_user)):
    return EcosystemService.unlink_dpgnotes(user["uid"])


@router.post("/ecosystem-links/anh")
def link_anh_account(payload: dict = Body(...), user: dict = Depends(require_authenticated_user)):
    try:
        return EcosystemService.link_anh(user["uid"], payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/ecosystem-links/anh")
def unlink_anh_account(user: dict = Depends(require_authenticated_user)):
    return EcosystemService.unlink_anh(user["uid"])


@router.put("/ecosystem-links/cookie-2fa")
def update_cookie_2fa_preference(payload: dict = Body(...), user: dict = Depends(require_authenticated_user)):
    links = EcosystemService.get_links(user["uid"])
    links["cookie2faEnabled"] = bool(payload.get("enabled", True))
    EcosystemService._save_links(user["uid"], links)
    return EcosystemService.get_links(user["uid"])

