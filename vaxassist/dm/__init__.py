"""Dialogue manager entry point. The app calls only handle_turn()."""
from vaxassist.dm.policy import BotReply, handle_turn

__all__ = ["BotReply", "handle_turn"]
