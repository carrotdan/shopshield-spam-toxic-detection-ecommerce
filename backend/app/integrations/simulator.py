"""Simulator channel (docs/06 §Simulator): decisions only, no actions."""

from app.integrations.base import ActionResult, ChannelContext, register


class SimulatorAdapter:
    type = "simulator"
    supports_polling = False

    def validate_config(self, cfg: dict) -> None:
        pass

    async def test_connection(self, cfg: dict) -> ActionResult:
        return ActionResult(True, False, "simulator channel (no actions)")

    async def fetch_new(self, channel: ChannelContext):
        raise NotImplementedError("simulator channels are fed through POST /v1/events")

    async def hide(self, channel: ChannelContext, event) -> ActionResult:
        return ActionResult(True, False, "simulator: hide skipped")

    async def restore(self, channel: ChannelContext, event) -> ActionResult:
        return ActionResult(True, False, "simulator: restore skipped")


register(SimulatorAdapter())
