"""V2 registration table for the bundled MiniMax H3 nodes.

Merged from ComfyUI-MiniMax-ContextIR (Copyright (C) 2026 oufeixinxinren,
GPL-3.0; see NOTICE-ComfyUI-MiniMax-ContextIR.md). The node classes keep the
V3 ``io.ComfyNode`` schema API, but this pack registers everything through
``NODE_CLASS_MAPPINGS``: ComfyUI only calls ``comfy_entrypoint`` when a module
does NOT export ``NODE_CLASS_MAPPINGS`` (see ``load_custom_node`` in
``nodes.py``), so a V3 extension would otherwise be skipped.

Node IDs and display names are byte-for-byte identical to the original pack so
existing workflows keep loading.
"""

from __future__ import annotations

from .h3_audio_select import MiniMaxH3AudioSelect
from .h3_chat import MiniMaxH3MultimodalChat
from .h3_context_ir import MiniMaxH3ContextIR
from .h3_fant_nodes import (
  MiniMaxH3MediaLoaderFantastic,
  MiniMaxH3ReferenceSplitter,
)
from .h3_sigma_refiner import H3SigmaRefiner as MiniMaxH3SigmaRefiner
from .h3_tiled_sampler import H3TiledSampler as MiniMaxH3TiledSampler
from .h3_unified import MiniMaxH3UnifiedToVideo

NODE_CLASS_MAPPINGS = {
  "MiniMaxH3UnifiedToVideo": MiniMaxH3UnifiedToVideo,
  "MiniMaxH3AudioSelect": MiniMaxH3AudioSelect,
  "MiniMaxH3ContextIR": MiniMaxH3ContextIR,
  "MiniMaxH3MultimodalChat": MiniMaxH3MultimodalChat,
  "MiniMaxH3MediaLoaderFantastic": MiniMaxH3MediaLoaderFantastic,
  "MiniMaxH3ReferenceSplitter": MiniMaxH3ReferenceSplitter,
  "MiniMaxH3TiledSampler": MiniMaxH3TiledSampler,
  "MiniMaxH3SigmaRefiner": MiniMaxH3SigmaRefiner,
}

NODE_DISPLAY_NAME_MAPPINGS = {
  "MiniMaxH3UnifiedToVideo": "MiniMax H3 Unified to Video",
  "MiniMaxH3AudioSelect": "MiniMax H3 Audio Select",
  "MiniMaxH3ContextIR": "MiniMax H3 Context IR",
  "MiniMaxH3MultimodalChat": "MiniMax H3 Multimodal Chat",
  "MiniMaxH3MediaLoaderFantastic": "Media Loader",
  "MiniMaxH3ReferenceSplitter": "Reference Splitter",
  "MiniMaxH3TiledSampler": "MiniMax H3 Tiled Sampler",
  "MiniMaxH3SigmaRefiner": "MiniMax H3 Sigma Refiner",
}

__all__ = [
  "NODE_CLASS_MAPPINGS",
  "NODE_DISPLAY_NAME_MAPPINGS",
]
