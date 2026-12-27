"""Tables the Go backend creates (AutoMigrate): the AI models may map only
columns those tables really have, or queries fail with UndefinedColumn.
Column sets copied from rextra_integrate after Go's migration."""
import pytest

from app.api.v1.features.career_profile.models.ikigai import (
    IkigaiCandidateProfession,
    IkigaiTotalScores,
)

GO_COLUMNS = {
    IkigaiCandidateProfession: {
        "id", "test_session_id", "candidates_data", "total_candidates",
        "generation_strategy", "max_candidates_limit", "generated_at",
    },
    IkigaiTotalScores: {
        "id", "test_session_id", "scores_data", "top_profession1_id",
        "top_profession2_id", "created_at",
    },
}


@pytest.mark.parametrize("model", list(GO_COLUMNS))
def test_model_maps_only_go_columns(model):
    mapped = {c.name for c in model.__table__.columns}
    assert mapped <= GO_COLUMNS[model], mapped - GO_COLUMNS[model]
