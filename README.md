# REXTRA-AI: The Intelligence Layer

**REXTRA-AI** adalah *core engine* berbasis AI yang mengelola seluruh logika penalaran (*reasoning*) dan pemetaan karier digital dalam ekosistem REXTRA. Dibangun menggunakan **FastAPI**, *service* ini dirancang khusus untuk menangani komputasi berat, orkestrasi LLM (Large Language Models), dan algoritma kecocokan karier yang kompleks.

Service ini bekerja secara hibrida berdampingan dengan Core Backend (Golang) yang menangani manajemen user dan transaksi non-AI.

## 🏗 System Architecture & Directory Mapping

Struktur proyek ini mengacu pada pola *Domain-Driven Design* (DDD) yang dimodifikasi untuk skalabilitas fitur AI.

| Folder / File | Fungsi & Deskripsi |
| :--- | :--- |
| `app/api/v1/features/` | **Domain Hub.** Tempat seluruh sub-fitur AI (seperti Career Profile) berada. |
| `app/prompts/` | **Prompt Registry.** Manajemen instruksi LLM terpusat menggunakan YAML (terpisah dari kode). |
| `app/shared/ai/` | **AI Infrastructure.** Base class dan Prompt Manager untuk standarisasi pemanggilan LLM. |
| `app/shared/` | **Shared Modules.** Utilitas global seperti Caching (Redis), Database Client, dan Response Builder. |
| `app/core/` | **Global Config.** Pengaturan environment, logging, dan sistem keamanan (JWT/Otorisasi). |
| `app/models/` | **Relational Schemas.** Definisi tabel database PostgreSQL terkait metadata profesi. |
| `docker/` | **Containerization.** Konfigurasi environment-specific (Dev/Prod) Dockerfile. |
| `alembic/` | **Database Migrations.** Log perubahan skema database secara kronologis. |
| `Makefile` | **Command Orchestrator.** Shortcut standar untuk menjalankan, migrasi, dan testing proyek. |

## 🚀 AI Feature Roadmap & Progress

Status pengembangan fitur AI pada branch `dev`??:

| Fitur | Sub-Fitur | Status | Deskripsi Teknis |
| :--- | :--- | :--- | :--- |
| **Career Profile** | RIASEC Engine | ✅ Done | Kalkulasi 6 tipe kepribadian berbasis algoritma Holland. |
| | Career Expansion | ✅ Done | Ekspansi 5 profesi kandidat menggunakan 4-tier matching logic. |
| | Ikigai Scoring | ✅ Done | Parallel batch scoring menggunakan Gemini (semantic matching). |
| | Final Narrative | ✅ Done | Generasi narasi personalisasi hasil rekomendasi via AI. |
| **Interview Lab** | Mock Interview | ⏳ Backlog | Simulasi wawancara adaptif berdasarkan profil karier user. |
| **CV Analyzer** | Skill Gap Analysis | ⏳ Backlog | Analisis kecocokan CV dengan target profesi digital. |

## 🛠 Branching Strategy

Proyek ini mengikuti standar *Git Flow* untuk menjaga stabilitas produksi:

*   **`main`**: Branch produksi. Hanya berisi kode yang sudah *stable* dan siap di-deploy ke lingkungan *Live*.
*   **`dev`**: Branch integrasi. Tempat penggabungan fitur-fitur baru sebelum masuk ke tahap *Staging*.
*   **`feature/*`**: Branch granular untuk pengembangan fitur spesifik. Harus di-merge ke `dev` melalui *Pull Request*.

## 📝 Revision & Updates

| Tanggal | Versi | Perubahan Utama | Author |
| :--- | :--- | :--- | :--- |
| 15-03-2026 | v1.0.0 | Initial release: Refactoring Career Profile & Rebranding REXTRA-AI. | REXTRA-Team |
| 15-03-2026 | v1.1.0 | Implementasi Prompt Management (YAML) & Base AI Service. | REXTRA-Team |
| 15-03-2026 | v1.2.0 | Migrasi Docker structure (Dev/Prod) & Makefile integration. | REXTRA-Team |

## ⚙️ Quick Start

Gunakan `Makefile` untuk mempercepat setup lingkungan:

```bash
# Setup environment development (Docker)
make build-docker ENV=dev

# Jalankan migrasi database di dalam container
make docker-migrate ENV=dev

# Jalankan seeder data profesi & RIASEC
make docker-seeder ENV=dev
```

## 🤖 Penyedia AI

Semua fitur AI (Kenali Diri dan CV) memakai satu penyedia yang dipilih di `.env`. Hanya key milik penyedia terpilih yang wajib diisi.

| `AI_PROVIDER` | Key | Model bawaan (bisa diganti) |
|---|---|---|
| `openrouter` (bawaan) | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL=google/gemini-3-flash-preview` |
| `anthropic` | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL=claude-haiku-5-5` |
| `openai` | `OPENAI_API_KEY` | `OPENAI_MODEL=gpt-6-luna` |
| `gemini` | `GEMINI_API_KEY` | `GEMINI_MODEL=gemini-3-flash-preview` |

Contoh `.env`:

```bash
AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=...
```

- Restart service setelah mengubah `.env`. Bila key kosong, `anthropic`, `openai` dan `gemini` menolak start dan menyebut nama variabelnya.
- `anthropic` membutuhkan package `anthropic` di image, jadi build ulang image yang dibuat sebelum package ini ditambahkan.
- `ANTHROPIC_MODEL` harus Claude 4.6 atau lebih baru.
- `gemini` hanya untuk uji dengan data fiktif: [ketentuan Google](https://ai.google.dev/gemini-api/terms) melarang aplikasi yang mungkin dipakai orang di bawah 18 tahun, dan paket gratisnya tidak boleh menerima data pribadi.
- File `docker-compose*` punya nilai `OPENROUTER_MODEL` bawaan sendiri.
