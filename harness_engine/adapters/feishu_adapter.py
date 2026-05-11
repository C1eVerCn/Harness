"""Feishu (Lark) Adapter - IM integration for Harness Engine."""

import hashlib
import hmac
import time
from dataclasses import dataclass
from typing import Any

import httpx

from ..core.interfaces import SafeOutput
from ..core.exceptions import HarnessError


@dataclass
class FeishuConfig:
    """Feishu bot configuration."""

    app_id: str = ""      # TODO: Set via environment
    app_secret: str = ""  # TODO: Set via environment
    bot_name: str = "Harness Bot"
    webhook_url: str = ""  # For outgoing webhook verification


class FeishuCard:
    """Feishu card message builder."""

    def __init__(self):
        self._elements = []

    def add_header(self, title: str, subtitle: str | None = None) -> "FeishuCard":
        """Add card header."""
        header = {"title": {"tag": "plain_text", "content": title}}
        if subtitle:
            header["subtitle"] = {"tag": "plain_text", "content": subtitle}
        self._elements.append({"tag": "header", "title": header})
        return self

    def add_text(self, content: str) -> "FeishuCard":
        """Add text element."""
        self._elements.append({
            "tag": "note",
            "elements": [{"tag": "plain_text", "content": content}],
        })
        return self

    def add_field(self, label: str, value: str) -> "FeishuCard":
        """Add a field (label: value)."""
        self._elements.append({
            "tag": "column_set",
            "flex_mode": "lark_md",
            "horizontalSpacing": "lark_md",
            "elements": [
                {
                    "tag": "column",
                    "width": "weighted",
                    "weight": 1,
                    "elements": [{"tag": "plain_text", "content": label, "text_align": "left"}],
                },
                {
                    "tag": "column",
                    "width": "weighted",
                    "weight": 2,
                    "elements": [{"tag": "plain_text", "content": value, "text_align": "left"}],
                },
            ],
        })
        return self

    def add_action(self, actions: list[dict]) -> "FeishuCard":
        """Add action buttons."""
        self._elements.append({"tag": "action", "actions": actions})
        return self

    def add_divider(self) -> "FeishuCard":
        """Add divider."""
        self._elements.append({"tag": "hr"})
        return self

    def build(self) -> dict:
        """Build card message."""
        return {
            "msg_type": "interactive",
            "card": {
                "config": {"wide_screen_mode": True},
                "elements": self._elements,
            },
        }


class FeishuAdapter:
    """
    Feishu (Lark) IM adapter for Harness Engine.

    Handles:
    - Webhook event receiving
    - Message sending
    - Card interactions
    - Signature verification
    """

    def __init__(self, config: FeishuConfig | None = None):
        self._config = config or FeishuConfig()
        self._tenant_access_token: str | None = None
        self._token_expires_at: float = 0
        self._client = httpx.AsyncClient(timeout=30.0)

    async def get_tenant_token(self) -> str:
        """Get tenant access token."""
        if self._tenant_access_token and time.time() < self._token_expires_at:
            return self._tenant_access_token

        response = await self._client.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={
                "app_id": self._config.app_id,
                "app_secret": self._config.app_secret,
            },
        )
        response.raise_for_status()
        data = response.json()

        if data.get("code") != 0:
            raise HarnessError(f"Failed to get tenant token: {data}")

        self._tenant_access_token = data["tenant_access_token"]
        self._token_expires_at = time.time() + data.get("expire", 7200) - 60

        return self._tenant_access_token

    def verify_signature(
        self,
        signature: str,
        timestamp: str,
        body: str,
    ) -> bool:
        """
        Verify Feishu webhook signature.

        Args:
            signature: Signature from header
            timestamp: Timestamp from header
            body: Raw request body

        Returns:
            True if signature is valid
        """
        if not self._config.app_secret:
            return True  # Skip verification if no secret

        string_to_sign = f"{timestamp}{body}"
        sign = hmac.new(
            self._config.app_secret.encode(),
            string_to_sign.encode(),
            hashlib.sha256,
        ).hexdigest()

        return sign == signature

    async def send_message(
        self,
        receive_id: str,
        msg_type: str = "text",
        content: str | dict | None = None,
    ) -> str:
        """
        Send message to user.

        Args:
            receive_id: User open ID or chat ID
            msg_type: Message type (text, post, interactive)
            content: Message content

        Returns:
            Message ID
        """
        token = await self.get_tenant_token()

        if isinstance(content, str):
            content = {"text": content}

        payload = {
            "receive_id": receive_id,
            "msg_type": msg_type,
            "content": content if isinstance(content, str) else content,
        }

        response = await self._client.post(
            "https://open.feishu.cn/open-apis/im/v1/messages",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
        )
        response.raise_for_status()
        data = response.json()

        if data.get("code") != 0:
            raise HarnessError(f"Failed to send message: {data}")

        return data["data"]["message_id"]

    async def send_card(
        self,
        receive_id: str,
        card: dict,
    ) -> str:
        """
        Send card message.

        Args:
            receive_id: User open ID
            card: Card message dict

        Returns:
            Message ID
        """
        return await self.send_message(receive_id, "interactive", card)

    async def send_safe_output(
        self,
        receive_id: str,
        output: SafeOutput,
    ) -> str:
        """
        Send SafeOutput as formatted card.

        Args:
            receive_id: User open ID
            output: SafeOutput from HarnessEngine

        Returns:
            Message ID
        """
        card = FeishuCard()
        card.add_header("Harness Engine 结果")

        if output.source:
            card.add_field("来源", output.source)

        if output.pii_detected:
            card.add_text("⚠️ 内容包含敏感信息，已脱敏")

        # Format content based on type
        if output.format == "json":
            import json
            content = json.dumps(output.content, ensure_ascii=False, indent=2)
        else:
            content = output.content

        card.add_text(content or "(无内容)")

        return await self.send_card(receive_id, card.build())

    async def reply_to_message(
        self,
        message_id: str,
        content: str | dict,
        msg_type: str = "text",
    ) -> str:
        """
        Reply to existing message.

        Args:
            message_id: Message ID to reply to
            content: Reply content
            msg_type: Message type

        Returns:
            New message ID
        """
        token = await self.get_tenant_token()

        if isinstance(content, str):
            content = {"text": content}

        payload = {
            "msg_type": msg_type,
            "content": content if isinstance(content, str) else content,
        }

        response = await self._client.post(
            f"https://open.feishu.cn/open-apis/im/v1/messages/{message_id}/reply",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
        )
        response.raise_for_status()
        data = response.json()

        if data.get("code") != 0:
            raise HarnessError(f"Failed to reply: {data}")

        return data["data"]["message_id"]

    async def handle_callback(self, callback_data: dict) -> dict | None:
        """
        Handle card interaction callback.

        Args:
            callback_data: Callback payload from Feishu

        Returns:
            Response action to take
        """
        action = callback_data.get("action", {})
        value = callback_data.get("value", {})

        return {
            "action": action,
            "value": value,
        }

    async def close(self) -> None:
        """Close HTTP client."""
        await self._client.aclose()
