from django.core.management.base import BaseCommand
from recipes.models import Recipe
from django.core.cache import cache
import logging

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Rebuilds the FAISS search index for recipe images'

    def handle(self, *args, **options):
        try:
            self.stdout.write('Rebuilding search index...')
            
            # Clear existing cache
            cache.delete('recipe_faiss_index')
            cache.delete('recipe_ids_list')
            
            # Build new index
            index, recipe_ids = Recipe.build_search_index()
            
            if index and recipe_ids:
                self.stdout.write(
                    self.style.SUCCESS(
                        f'Successfully rebuilt search index with {len(recipe_ids)} recipes'
                    )
                )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        'No recipes found or error building index'
                    )
                )
                
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f'Error rebuilding search index: {str(e)}'
                )
            ) 