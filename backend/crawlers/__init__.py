from .base import Candidate, SourceUnavailable
from .freepngimg import FreePNGimg
from .pixabay import PixabayCutout, PixabayPhoto
from .pngimg import PNGimg
from .purepng import PurePNG
from .wikimedia import WikimediaCommons

SOURCES = {
    source.id: source
    for source in (PixabayPhoto(), PixabayCutout(), WikimediaCommons(), PNGimg(), PurePNG(), FreePNGimg())
}

__all__ = ["Candidate", "SOURCES", "SourceUnavailable"]
