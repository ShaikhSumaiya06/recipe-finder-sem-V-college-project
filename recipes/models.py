from django.db import models
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.core.files.storage import default_storage
import uuid
import os
import logging
import numpy as np
import tempfile
import io
from PIL import Image
from .image_utils import extract_features, build_faiss_index, find_similar_images, batch_extract_features
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.core.cache import cache
from typing import List, Dict, Optional
from tqdm import tqdm

logger = logging.getLogger(__name__)

# Cache keys
FAISS_INDEX_KEY = 'recipe_faiss_index'
RECIPE_IDS_KEY = 'recipe_ids_list'
FEATURE_BATCH_SIZE = 32

class MainIngredient(models.Model):
  id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
  ingredient_name = models.CharField(max_length=100, unique=True)
  class Meta:
    ordering = ('ingredient_name', )

  def __str__(self) -> str:
    return self.ingredient_name

class Type(models.Model):
  id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
  type_name = models.CharField(max_length=100, unique=True)
  class Meta:
    ordering = ('type_name', )
    
  def __str__(self) -> str:
    return self.type_name

class PrepTime(models.Model):
  id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
  prep_time = models.CharField(max_length=100, unique=True)
  class Meta:
    ordering = ('prep_time', )
    
  def __str__(self) -> str:
    return self.prep_time

class Cuisine(models.Model):
  id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
  cuisine_name = models.CharField(max_length=100, unique=True)
  class Meta:
    ordering = ('cuisine_name', )  
    
  def __str__(self) -> str:
    return self.cuisine_name

class Allergen(models.Model):
  id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
  name = models.CharField(max_length=100, unique=True)
  
  class Meta:
    ordering = ('name', )
    
  def __str__(self) -> str:
    return self.name

class UserAllergen(models.Model):
  id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
  user = models.ForeignKey(User, on_delete=models.CASCADE)
  allergen = models.ForeignKey(Allergen, on_delete=models.CASCADE)
  
  class Meta:
    unique_together = ('user', 'allergen')
    
  def __str__(self) -> str:
    return f"{self.user.username} - {self.allergen.name}"

class Recipe(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipe_author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    recipe_name = models.CharField(max_length=150, unique=True)
    recipe_description = models.TextField(null=True, blank=True)
    recipe_method = models.TextField(default="")
    recipe_ingredients = models.TextField(default="", max_length=2000)
    recipe_image = models.ImageField(upload_to='recipes/', default='recipes/default.jpg')
    recipe_cuisine = models.ForeignKey('Cuisine', on_delete=models.CASCADE, null=True)
    recipe_type = models.ForeignKey('Type', on_delete=models.CASCADE, null=True)
    recipe_main_ingredient = models.ForeignKey('MainIngredient', on_delete=models.CASCADE, null=True)
    recipe_prep_time = models.ForeignKey('PrepTime', on_delete=models.CASCADE, null=True)
    allergens = models.ManyToManyField('Allergen', blank=True)
    image_features = models.JSONField(default=list, blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self) -> str:
        return self.recipe_name

    def extract_image_features(self) -> Optional[List[float]]:
        """Extract features from recipe image"""
        temp_path = None
        try:
            if not self.recipe_image:
                return None

            # Get image path or create temporary file
            if hasattr(self.recipe_image, 'path') and os.path.exists(self.recipe_image.path):
                image_path = self.recipe_image.path
            else:
                # Create a unique temporary file name
                temp_dir = tempfile.gettempdir()
                temp_name = f"recipe_{uuid.uuid4().hex[:8]}.jpg"
                temp_path = os.path.join(temp_dir, temp_name)
                
                # Read and write image data
                with open(temp_path, 'wb') as f:
                    f.write(self.recipe_image.read())
                image_path = temp_path

            # Extract features
            features = extract_features(image_path)
            if features is not None:
                return features.tolist()
            
            return None
            
        except Exception as e:
            logger.error(f"Error extracting image features: {str(e)}")
            return None
        finally:
            # Clean up temporary file if created
            try:
                if temp_path and os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception as e:
                logger.warning(f"Error cleaning up temporary file: {str(e)}")

    def save(self, *args, **kwargs):
        """Override save to extract features on creation/update"""
        # Check if this is a new instance or if the image has changed
        if not self.pk or (self.pk and Recipe.objects.get(pk=self.pk).recipe_image != self.recipe_image):
            # Extract features before saving
            features = self.extract_image_features()
            if features:
                self.image_features = features
                logger.info(f"Extracted features for {self.recipe_name}")
                
                # Clear cache to force index rebuild
                cache.delete(FAISS_INDEX_KEY)
                cache.delete(RECIPE_IDS_KEY)
            else:
                logger.warning(f"Could not extract features for {self.recipe_name}")
        
        super().save(*args, **kwargs)

    @staticmethod
    def build_search_index():
        """Build FAISS index from all recipe features"""
        try:
            # Get cached index
            cached_index = cache.get(FAISS_INDEX_KEY)
            cached_ids = cache.get(RECIPE_IDS_KEY)
            
            if cached_index and cached_ids:
                return cached_index, cached_ids
            
            # Get all recipes with images
            recipes = Recipe.objects.exclude(recipe_image='')
            
            # Collect image paths and IDs
            image_paths = []
            recipe_ids = []
            
            for recipe in recipes:
                if hasattr(recipe.recipe_image, 'path') and os.path.exists(recipe.recipe_image.path):
                    image_paths.append(recipe.recipe_image.path)
                    recipe_ids.append(str(recipe.id))
            
            if not image_paths:
                return None, []
            
            # Extract features in batches
            features_dict = batch_extract_features(image_paths, batch_size=FEATURE_BATCH_SIZE)
            
            # Build feature vectors list in the same order as recipe_ids
            feature_vectors = []
            valid_recipe_ids = []
            
            for path, recipe_id in zip(image_paths, recipe_ids):
                if path in features_dict:
                    feature_vectors.append(features_dict[path])
                    valid_recipe_ids.append(recipe_id)
            
            # Build index
            if feature_vectors:
                index = build_faiss_index(feature_vectors)
                if index:
                    # Cache the index and IDs
                    cache.set(FAISS_INDEX_KEY, index, timeout=3600)  # Cache for 1 hour
                    cache.set(RECIPE_IDS_KEY, valid_recipe_ids, timeout=3600)
                    return index, valid_recipe_ids
            
            return None, []
            
        except Exception as e:
            logger.error(f"Error building search index: {str(e)}")
            return None, []

    @staticmethod
    def find_similar_recipes(query_features, threshold=0.5, max_results=5):
        """Find similar recipes using FAISS"""
        try:
            if query_features is None:
                return []

            # Convert query features to numpy array
            query_features = np.array(query_features)
            
            # Get or build index
            index, recipe_ids = Recipe.build_search_index()
            if not index or not recipe_ids:
                return []
            
            # Find similar recipes
            similar_recipes = find_similar_images(
                query_features=query_features,
                index=index,
                recipe_ids=recipe_ids,
                k=max_results
            )
            
            # Format results
            results = []
            for recipe_id, score in similar_recipes:
                try:
                    recipe = Recipe.objects.get(id=recipe_id)
                    if score >= threshold:
                        results.append({
                            'recipe': recipe,
                            'score': score
                        })
                except Recipe.DoesNotExist:
                    continue
            
            return results
            
        except Exception as e:
            logger.error(f"Error finding similar recipes: {str(e)}")
            return []

@receiver(post_save, sender=Recipe)
def update_search_index(sender, instance, **kwargs):
    """Update search index when a recipe is saved"""
    cache.delete(FAISS_INDEX_KEY)
    cache.delete(RECIPE_IDS_KEY)

@receiver(post_delete, sender=Recipe)
def cleanup_search_index(sender, instance, **kwargs):
    """Clean up search index when a recipe is deleted"""
    cache.delete(FAISS_INDEX_KEY)
    cache.delete(RECIPE_IDS_KEY)

class Rating(models.Model):
  id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
  rated_user = models.ForeignKey(
      User,
      on_delete=models.CASCADE,
      null=False
  )
  rating_recipe = models.ForeignKey(
      Recipe,
      on_delete=models.CASCADE,
      null=False
  )
  rating = models.IntegerField(
        null=False,
        validators=[
            MaxValueValidator(5),
            MinValueValidator(1)
        ]
     )
    
  def __str__(self) -> str:
    return str(self.rating)

class ImageSearchQuery(models.Model):
    """Model to store image search queries"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    query_image = models.ImageField(upload_to='searches/')
    image_features = models.JSONField(default=list, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def extract_image_features(self):
        """Extract features from the query image"""
        temp_path = None
        try:
            if not self.query_image:
                logger.error("No query image available")
                return None

            # Create a unique temporary file name
            temp_dir = tempfile.gettempdir()
            temp_name = f"search_{uuid.uuid4().hex[:8]}.jpg"
            temp_path = os.path.join(temp_dir, temp_name)
            
            # Read image data
            image_data = self.query_image.read()
            
            # Write to temporary file
            with open(temp_path, 'wb') as f:
                f.write(image_data)
            
            # Extract features
            features = extract_features(temp_path)
            
            if features is not None:
                return features.tolist()
            else:
                logger.error("Failed to extract features from image")
                return None
                
        except Exception as e:
            logger.error(f"Error extracting features from search image: {str(e)}")
            return None
        finally:
            # Clean up temporary file
            try:
                if temp_path and os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception as e:
                logger.warning(f"Error cleaning up temporary file: {str(e)}")
    
    def save(self, *args, **kwargs):
        # Extract features on first save
        if not self.pk:
            features = self.extract_image_features()
            if features:
                self.image_features = features
            else:
                logger.error("Failed to extract features during save")
        super().save(*args, **kwargs)
  
    def find_similar_recipes(self, threshold=0.25, max_results=10):
      """Find similar recipes using enhanced matching algorithm"""
      try:
          if not self.image_objects:
              return []

          # Get all recipes
          recipes = Recipe.objects.all()
          recipe_scores = []

          query_objects = self.image_objects
          
          for recipe in recipes:
              if not recipe.image_objects:
                  continue
                  
              recipe_objects = recipe.image_objects
              score = 0.0
              matches = {
                  'ingredients': [],
                  'contexts': [],
                  'categories': [],
                  'cuisines': [],
                  'colors': []
              }

              # 1. Direct Object Detection Matching (30% weight)
              query_detections = {d['name']: d['confidence'] for d in query_objects.get('direct_detections', [])}
              recipe_detections = {d['name']: d['confidence'] for d in recipe_objects.get('direct_detections', [])}
              
              common_detections = set(query_detections.keys()) & set(recipe_detections.keys())
              if common_detections:
                  detection_score = sum(min(query_detections[obj], recipe_detections[obj]) for obj in common_detections)
                  score += 0.3 * (detection_score / max(len(query_detections), len(recipe_detections)))
                  matches['ingredients'].extend(list(common_detections))

              # 2. Implied Ingredients Matching (20% weight)
              query_ingredients = set(query_objects.get('implied_ingredients', []))
              recipe_ingredients = set(recipe_objects.get('implied_ingredients', []))
              
              common_ingredients = query_ingredients & recipe_ingredients
              if common_ingredients:
                  ingredient_score = len(common_ingredients) / max(len(query_ingredients), len(recipe_ingredients))
                  score += 0.2 * ingredient_score
                  matches['ingredients'].extend(list(common_ingredients))

              # 3. Cooking Context Matching (15% weight)
              query_contexts = set(query_objects.get('contexts', []))
              recipe_contexts = set(recipe_objects.get('contexts', []))
              
              common_contexts = query_contexts & recipe_contexts
              if common_contexts:
                  context_score = len(common_contexts) / max(len(query_contexts), len(recipe_contexts))
                  score += 0.15 * context_score
                  matches['contexts'].extend(list(common_contexts))

              # 4. Food Category Matching (15% weight)
              query_categories = set(query_objects.get('categories', []))
              recipe_categories = set(recipe_objects.get('categories', []))
              
              common_categories = query_categories & recipe_categories
              if common_categories:
                  category_score = len(common_categories) / max(len(query_categories), len(recipe_categories))
                  score += 0.15 * category_score
                  matches['categories'].extend(list(common_categories))

              # 5. Cuisine Matching (10% weight)
              query_cuisines = set(query_objects.get('cuisines', []))
              recipe_cuisines = set(recipe_objects.get('cuisines', []))
              
              common_cuisines = query_cuisines & recipe_cuisines
              if common_cuisines:
                  cuisine_score = len(common_cuisines) / max(len(query_cuisines), len(recipe_cuisines))
                  score += 0.10 * cuisine_score
                  matches['cuisines'].extend(list(common_cuisines))

              # 6. Color Profile Matching (10% weight)
              if 'colors' in query_objects and 'colors' in recipe_objects:
                  query_colors = query_objects['colors']
                  recipe_colors = recipe_objects['colors']
                  
                  # Compare dominant colors
                  color_similarity = 0
                  for qc in query_colors[:3]:  # Compare top 3 colors
                      for rc in recipe_colors[:3]:
                          # Calculate color distance (simple Euclidean distance)
                          r1, g1, b1 = qc['rgb']
                          r2, g2, b2 = rc['rgb']
                          distance = ((r1-r2)**2 + (g1-g2)**2 + (b1-b2)**2)**0.5
                          
                          # Convert distance to similarity (closer = higher score)
                          similarity = max(0, 1 - distance/441.67)  # 441.67 is max possible distance
                          color_similarity = max(color_similarity, similarity)
                  
                  score += 0.10 * color_similarity
                  matches['colors'].append(f"Color similarity: {color_similarity:.2f}")

              # Only include recipes that meet minimum threshold
              if score >= threshold:
                  recipe_scores.append({
                      'recipe': recipe,
                      'score': score,
                      'matches': matches
                  })

          # Sort by score and return top results
          recipe_scores.sort(key=lambda x: x['score'], reverse=True)
          return recipe_scores[:max_results]

      except Exception as e:
          logger.error(f"Error finding similar recipes: {str(e)}")
          return []