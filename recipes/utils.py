# utils.py
import cv2
import numpy as np
from django.core.files.base import ContentFile
from .models import Recipe
import tempfile
import os
import logging

logger = logging.getLogger(__name__)

class RecipeImageSearchEngine:
    def __init__(self):
        # Initialize both ORB and SIFT detectors
        self.orb = cv2.ORB_create(nfeatures=1000)
        self.sift = cv2.SIFT_create()
        self.bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)  # For ORB
        self.flann = cv2.FlannBasedMatcher(
            dict(algorithm=1, trees=5),  # FLANN_INDEX_KDTREE
            dict(checks=50)
        )  # For SIFT
    
    def extract_features_from_upload(self, image_file):
        """Extract both ORB and SIFT features from uploaded image file"""
        try:
            # Create temporary file to save uploaded image
            with tempfile.NamedTemporaryFile(delete=False, suffix='.jpg') as temp_file:
                for chunk in image_file.chunks():
                    temp_file.write(chunk)
                temp_path = temp_file.name

            # Read image with OpenCV
            img = cv2.imread(temp_path)
            
            # Clean up temporary file
            os.unlink(temp_path)
            
            if img is None:
                logger.error("Failed to read uploaded image")
                return None

            # Convert to grayscale
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

            # Extract ORB features
            orb_kp, orb_desc = self.orb.detectAndCompute(gray, None)
            
            # Extract SIFT features
            sift_kp, sift_desc = self.sift.detectAndCompute(gray, None)
            
            # Convert descriptors to lists and ensure proper types
            orb_features = orb_desc.tolist() if orb_desc is not None else []
            sift_features = sift_desc.tolist() if sift_desc is not None else []
            
            return {
                'orb': orb_features,
                'sift': sift_features,
                'dimensions': {
                    'width': img.shape[1],
                    'height': img.shape[0]
                }
            }
            
        except Exception as e:
            logger.error(f"Error extracting features from upload: {e}")
            return None
    
    def find_similar_recipes(self, query_features, threshold=0.15, limit=10):
        """Find similar recipes based on image features using both ORB and SIFT"""
        if not query_features or not isinstance(query_features, dict):
            return []
        
        similar_recipes = []
        recipes_with_features = Recipe.objects.exclude(image_features__isnull=True)
        
        # Convert query features to numpy arrays with correct types
        query_orb = np.array(query_features.get('orb', []), dtype=np.uint8)
        query_sift = np.array(query_features.get('sift', []), dtype=np.float32)
        
        if len(query_orb) == 0 and len(query_sift) == 0:
            logger.warning("No valid features in query image")
            return []
        
        for recipe in recipes_with_features:
            try:
                if not recipe.image_features:
                    continue
                    
                # Get stored features
                stored_features = recipe.image_features
                
                # Calculate similarity scores
                orb_score = 0
                sift_score = 0
                
                # Compare ORB features if available
                if query_orb.size > 0 and stored_features.get('orb'):
                    stored_orb = np.array(stored_features['orb'], dtype=np.uint8)
                    if stored_orb.size > 0:
                        orb_score = self._compare_orb_features(query_orb, stored_orb)
                
                # Compare SIFT features if available
                if query_sift.size > 0 and stored_features.get('sift'):
                    stored_sift = np.array(stored_features['sift'], dtype=np.float32)
                    if stored_sift.size > 0:
                        sift_score = self._compare_sift_features(query_sift, stored_sift)
                
                # Calculate weighted average score
                if query_orb.size > 0 and query_sift.size > 0:
                    # Both features available - weighted average
                    combined_score = 0.4 * orb_score + 0.6 * sift_score
                elif query_orb.size > 0:
                    # Only ORB features
                    combined_score = orb_score
                elif query_sift.size > 0:
                    # Only SIFT features
                    combined_score = sift_score
                else:
                    combined_score = 0
                
                if combined_score > threshold:
                    match_type = 'exact' if combined_score > 0.8 else 'similar'
                    similar_recipes.append({
                        'recipe': recipe,
                        'score': combined_score,
                        'match_type': match_type
                    })
            
            except Exception as e:
                logger.error(f"Error processing recipe {recipe.recipe_name}: {e}")
                continue
        
        # Sort by similarity score (descending)
        similar_recipes.sort(key=lambda x: x['score'], reverse=True)
        return similar_recipes[:limit]
    
    def _compare_orb_features(self, desc1, desc2):
        """Compare ORB features using Hamming distance"""
        try:
            if desc1.shape[0] == 0 or desc2.shape[0] == 0:
                return 0
                
            # Ensure descriptors are 2D
            if len(desc1.shape) == 1:
                desc1 = desc1.reshape(1, -1)
            if len(desc2.shape) == 1:
                desc2 = desc2.reshape(1, -1)
                
            # Match descriptors
            matches = self.bf.match(desc1, desc2)
            
            # Sort matches by distance
            matches = sorted(matches, key=lambda x: x.distance)
            
            # Calculate similarity based on good matches
            good_matches = [m for m in matches if m.distance < 50]
            similarity = len(good_matches) / max(desc1.shape[0], desc2.shape[0])
            
            return min(similarity * 2, 1.0)  # Scale up but cap at 1.0
            
        except Exception as e:
            logger.error(f"Error comparing ORB features: {e}")
            return 0
    
    def _compare_sift_features(self, desc1, desc2):
        """Compare SIFT features using FLANN matcher"""
        try:
            if desc1.shape[0] == 0 or desc2.shape[0] == 0:
                return 0
                
            # Ensure descriptors are 2D
            if len(desc1.shape) == 1:
                desc1 = desc1.reshape(1, -1)
            if len(desc2.shape) == 1:
                desc2 = desc2.reshape(1, -1)
                
            # Find 2 nearest matches for ratio test
            matches = self.flann.knnMatch(desc1, desc2, k=2)
            
            # Apply ratio test
            good_matches = []
            for match_group in matches:
                if len(match_group) == 2:  # Ensure we have 2 matches for ratio test
                    m, n = match_group
                    if m.distance < 0.7 * n.distance:  # Lowe's ratio test
                        good_matches.append(m)
            
            # Calculate similarity score
            similarity = len(good_matches) / max(desc1.shape[0], desc2.shape[0])
            return min(similarity * 2, 1.0)  # Scale up but cap at 1.0
            
        except Exception as e:
            logger.error(f"Error comparing SIFT features: {e}")
            return 0
