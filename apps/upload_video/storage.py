from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateSubtitleStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(location=settings.PRIVATE_SUBTITLE_ROOT, base_url=None)

    def url(self, name):
        raise ValueError('Private media files are served through authenticated views.')
