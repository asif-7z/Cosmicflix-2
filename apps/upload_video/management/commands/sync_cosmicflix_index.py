from django.core.management.base import BaseCommand, CommandError

from ai.rag.build_index import build_index
from ai.rag.extract_data import extract_movies


class Command(BaseCommand):
    help = 'Refresh the CosmicFlix catalog JSON and rebuild its existing FAISS index.'

    def handle(self, *args, **options):
        try:
            extract_movies()
            build_index()
        except Exception as error:
            raise CommandError(f'CosmicFlix FAISS synchronization failed: {error}') from error
        self.stdout.write(self.style.SUCCESS('CosmicFlix catalog and FAISS index are synchronized.'))
