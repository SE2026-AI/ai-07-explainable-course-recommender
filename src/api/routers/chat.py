"""Endpoint chat có phiên, chỉ đọc; không cho client chọn chủ tài khoản."""

from fastapi import APIRouter, Depends

from src.api.deps import AuthenticatedUser, current_user, get_repo, get_user_store
from src.api.schemas.chat import ChatMessageIn, ChatMessageOut
from src.api.schemas.common import V2_ERROR_RESPONSES
from src.api.services.chat import answer_chat
from src.api.services.chat_limits import ChatLimits, get_chat_limits
from src.api.services.chat_model import ChatModelConfig, get_chat_model_config
from src.data.repository import Repository
from src.data.user_data import UserDataStore

router = APIRouter(tags=["Chat giải thích v2"])


@router.post(
    "/me/chat/messages",
    response_model=ChatMessageOut,
    responses={**V2_ERROR_RESPONSES, 429: {**V2_ERROR_RESPONSES[429], "description": "Vượt hạn mức hỏi đáp"}},
    summary="Giải thích dữ liệu học vụ của người đang đăng nhập (chỉ đọc)",
)
def post_chat_message(
    body: ChatMessageIn,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    repo: Repository = Depends(get_repo),  # noqa: B008
    store: UserDataStore = Depends(get_user_store),  # noqa: B008
    model: ChatModelConfig = Depends(get_chat_model_config),  # noqa: B008
    quota: ChatLimits = Depends(get_chat_limits),  # noqa: B008
) -> ChatMessageOut:
    allowed = quota.admit(user.id, body.allow_model and model.available)
    return answer_chat(body, user.id, repo, store, model, allowed)
