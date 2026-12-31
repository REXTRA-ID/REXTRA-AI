# app/api/v1/dependencies/auth.py
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
import jwt
from app.core.age import ai_access
from app.core.config import settings
from app.db.session import get_db
from app.db.models.user import User
import uuid

ALLOWED_ROLES = {"USER", "EXPERT"}

# Tokens are issued by the Golang backend: HS256, signed with the shared
# JWT_SECRET, carrying user_id and a "purpose" claim.
JWT_ALGORITHM = "HS256"
ACCESS_PURPOSE = "access"

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_access_token(token: str) -> uuid.UUID:
    """Verify a login token from the Golang backend and return its user id.

    Rejects bad signatures, expired tokens, tokens without exp, and email-link
    tokens (verify_email / reset_password). Access tokens issued before the
    purpose claim existed have none and are still accepted.
    """
    try:
        claims = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp"]},
        )
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token sudah kedaluwarsa, silakan login ulang")
    except jwt.InvalidTokenError:
        raise _unauthorized("Token tidak valid")

    if claims.get("purpose") not in (None, "", ACCESS_PURPOSE):
        raise _unauthorized("Token tidak valid")

    try:
        return uuid.UUID(str(claims.get("user_id")))
    except ValueError:
        raise _unauthorized("Token tidak valid")


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db)
) -> User:
    """
    Ambil user dari header `Authorization: Bearer <JWT>`.

    JWT diterbitkan oleh backend Golang dan diverifikasi di sini dengan
    JWT_SECRET yang sama, jadi user_id tidak bisa dipalsukan oleh klien.
    Header x-user-id tidak lagi dipercaya.
    """
    if credentials is None:
        raise _unauthorized("Token tidak ditemukan")

    user_uuid = decode_access_token(credentials.credentials)

    user = db.query(User).filter(User.id == user_uuid).first()
    if not user:
        raise _unauthorized("User tidak ditemukan")
    return user


async def require_career_test_role(
    current_user: User = Depends(get_current_user)
) -> User:
    """
    Pastikan user punya role yang diizinkan untuk tes profil karier.
    Role yang diizinkan: USER, EXPERT.
    """
    if current_user.role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{current_user.role}' tidak memiliki akses ke tes profil karier"
        )
    return current_user


async def require_active_membership(
    current_user: User = Depends(require_career_test_role),
    db: Session = Depends(get_db)
) -> User:
    """
    Cek status membership user.
    
    === TODO: IMPLEMENTASI MEMBERSHIP (BELUM AKTIF) ===
    
    File yang perlu dimodifikasi saat diaktifkan:
    - app/db/models/membership.py  → tambah model UserMembership
    - app/api/v1/dependencies/auth.py → file ini, aktifkan logika di bawah
    
    Langkah implementasi:
    1. Konfirmasi nama tabel membership dengan tim Golang
       (kemungkinan: user_memberships / subscriptions / user_plans)
    2. Buat model SQLAlchemy di app/db/models/membership.py
    3. Query:
       membership = db.query(UserMembership).filter(
           UserMembership.user_id == current_user.id,
           UserMembership.status == "ACTIVE",
           UserMembership.expired_at > datetime.utcnow()
       ).first()
       if not membership:
           raise HTTPException(status_code=403, detail="Membership tidak aktif atau sudah expired")
    
    Untuk sekarang: semua user yang sudah lolos role check dianggap memiliki membership sah.
    """
    # TODO: Aktifkan pengecekan membership setelah nama tabel dikonfirmasi
    return current_user


AI_ACCESS_MESSAGES = {
    "birth_date_required": "Isi tanggal lahirmu dulu untuk memakai fitur AI. Token tidak terpotong.",
    "age_restricted": "Fitur AI hanya untuk usia 18 tahun ke atas. Token tidak terpotong.",
    "consent_required": "Setujui dulu pemakaian AI di Profil, bagian Fitur AI dan datamu. Token tidak terpotong.",
}


async def require_ai_access(current_user: User = Depends(require_active_membership)) -> User:
    """For routes that may call the AI provider; runs before any token is charged."""
    access = ai_access(current_user.birth_date, current_user.ai_consent_at)
    if access != "allowed":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": access, "message": AI_ACCESS_MESSAGES[access]},
        )
    return current_user
