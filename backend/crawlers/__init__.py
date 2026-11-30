from .base import Candidate, SourceUnavailable
from .freepngimg import FreePNGimg
from .pngimg import PNGimg
from .purepng import PurePNG
from .wikimedia import WikimediaCommons

SOURCES = {source.id: source for source in (WikimediaCommons(), PNGimg(), PurePNG(), FreePNGimg())}

__all__ = ["Candidate", "SOURCES", "SourceUnavailable"]
