# app/api/v1/categories/career_profile/services/personality_service.py
"""
PersonalityService — Generate narasi kepribadian RIASEC via Gemini.
"""
import structlog
from app.api.v1.features.career_profile.services.ai_service import career_profile_ai_service
from app.shared.cache import cache_get_raw, cache_set_raw

logger = structlog.get_logger()

class PersonalityService:
    @staticmethod
    async def get_personality_about_text(
        riasec_code: str,
        riasec_title: str,
        riasec_description: str,
    ) -> str:
        """
        Ambil narasi 'Tentang Kode' dari cache atau generate via Gemini.
        Di-cache per kode RIASEC — tidak personal, sama untuk semua user.
        """
        cache_key = f"personality_about:{riasec_code}"

        cached = cache_get_raw(cache_key)
        if cached:
            return cached

        try:
            # Panggil CareerProfileAIService (Prompt & AI logic tersentralisasi)
            text = await career_profile_ai_service.generate_personality_about(
                riasec_code=riasec_code,
                riasec_title=riasec_title,
                riasec_description=riasec_description
            )

            if text:
                cache_set_raw(cache_key, text, ttl=7 * 24 * 3600)

            return text

        except Exception as e:
            logger.error("personality_about_generation_failed", riasec_code=riasec_code, error=str(e))
            return (
                "Kekuatan utamamu tergambar dari kode ini. "
                "Memiliki potensi besar jika dikembangkan dengan baik."
            )
