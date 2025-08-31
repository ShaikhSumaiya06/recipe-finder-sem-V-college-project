import torch
import clip
import faiss
import numpy as np
from PIL import Image
import logging
from pathlib import Path
import os
from django.conf import settings
from typing import List, Tuple, Optional, Dict
import ftfy
import regex
from tqdm import tqdm
from transformers import CLIPProcessor, CLIPModel
from torch.utils.data import DataLoader
from torchvision.transforms import Compose, Resize, CenterCrop, ToTensor, Normalize
import cv2

logger = logging.getLogger(__name__)

# Initialize CLIP model
try:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model_id = "openai/clip-vit-base-patch32"
    model = CLIPModel.from_pretrained(model_id).to(device)
    processor = CLIPProcessor.from_pretrained(model_id)
    logger.info(f"Successfully loaded CLIP model on {device}")
except Exception as e:
    logger.error(f"Error loading CLIP model: {str(e)}")
    model = None
    processor = None

# Initialize FAISS index
FEATURE_DIMENSION = 512  # CLIP ViT-B/32 feature dimension
index = faiss.IndexFlatIP(FEATURE_DIMENSION)  # Inner product index for cosine similarity

# Initialize OpenCV feature detector
try:
    orb = cv2.ORB_create(nfeatures=1000)
    logger.info("Successfully initialized OpenCV ORB detector")
except Exception as e:
    logger.error(f"Error initializing ORB detector: {str(e)}")
    orb = None

def preprocess_image(image_path: str) -> Optional[torch.Tensor]:
    """Preprocess image for CLIP model with enhanced handling"""
    try:
        # Check if file exists and is readable
        if not os.path.exists(image_path) or not os.access(image_path, os.R_OK):
            logger.error(f"Image file not accessible: {image_path}")
            return None
            
        with Image.open(image_path) as image:
            # Convert image to RGB if needed
            if image.mode != "RGB":
                image = image.convert("RGB")
                
            # Check for minimum image dimensions
            if image.width < 50 or image.height < 50:
                logger.warning(f"Image too small: {image_path} ({image.width}x{image.height})")
                return None
                
            # Resize very large images to improve processing
            max_dimension = 1024
            if image.width > max_dimension or image.height > max_dimension:
                # Calculate new dimensions while preserving aspect ratio
                if image.width > image.height:
                    new_width = max_dimension
                    new_height = int(image.height * (max_dimension / image.width))
                else:
                    new_height = max_dimension
                    new_width = int(image.width * (max_dimension / image.height))
                image = image.resize((new_width, new_height), Image.LANCZOS)
                
            # Process image with CLIP processor
            inputs = processor(images=image, return_tensors="pt", padding=True)
            return inputs.to(device)
    except Exception as e:
        logger.error(f"Error preprocessing image {image_path}: {str(e)}")
        return None

def extract_features(image_path: str, retry_count: int = 0, max_retries: int = 2) -> Optional[np.ndarray]:
    """Extract feature vector from image using CLIP with improved processing and retry mechanism"""
    try:
        if not model or not processor:
            logger.error("CLIP model not initialized")
            return None

        # Preprocess image with error handling
        inputs = preprocess_image(image_path)
        if inputs is None:
            logger.warning(f"Failed to preprocess image: {image_path}")
            return None

        # Extract features with improved error handling
        with torch.no_grad():
            try:
                # Get image features
                image_features = model.get_image_features(**inputs)
                
                # Ensure features are valid (no NaN or Inf values)
                if torch.isnan(image_features).any() or torch.isinf(image_features).any():
                    logger.warning(f"Invalid feature values detected in {image_path}")
                    # Try to fix NaN/Inf values
                    image_features = torch.nan_to_num(image_features, nan=0.0, posinf=1.0, neginf=-1.0)
                    
                # Normalize features properly
                feature_norm = image_features.norm(dim=-1, keepdim=True)
                if feature_norm.min() > 0:  # Avoid division by zero
                    image_features = image_features / feature_norm
                else:
                    logger.warning(f"Zero norm detected in features for {image_path}")
                    # Create a default feature vector if normalization fails
                    image_features = torch.ones_like(image_features) / torch.sqrt(torch.tensor(image_features.shape[-1], dtype=torch.float32))
                    
                # Convert to numpy and ensure correct dtype
                features = image_features.cpu().numpy().astype(np.float32)
                
                # Final validation check
                if np.isnan(features).any() or np.isinf(features).any():
                    logger.error(f"Still have invalid values after fixing: {image_path}")
                    # Last resort: create a random but valid feature vector
                    features = np.random.randn(*features.shape).astype(np.float32)
                    features = features / np.linalg.norm(features, axis=-1, keepdims=True)
                
                return features.flatten()
            except Exception as e:
                logger.error(f"Error in feature extraction process: {str(e)}")
                if retry_count < max_retries:
                    logger.info(f"Retrying feature extraction (attempt {retry_count + 1}/{max_retries})")
                    return extract_features(image_path, retry_count + 1, max_retries)
                return None

    except Exception as e:
        logger.error(f"Error extracting features: {str(e)}")
        if retry_count < max_retries:
            logger.info(f"Retrying feature extraction (attempt {retry_count + 1}/{max_retries})")
            return extract_features(image_path, retry_count + 1, max_retries)
        return None

def build_faiss_index(feature_vectors: List[np.ndarray]) -> Optional[faiss.Index]:
    """Build FAISS index from feature vectors"""
    try:
        if not feature_vectors:
            return None

        # Convert list to numpy array
        features = np.vstack(feature_vectors)
        
        # Normalize features
        faiss.normalize_L2(features)
        
        # Build index
        index = faiss.IndexFlatIP(FEATURE_DIMENSION)
        index.add(features)
        
        return index
        
    except Exception as e:
        logger.error(f"Error building FAISS index: {str(e)}")
        return None

def compute_opencv_features(image_path: str) -> Optional[Tuple[List[cv2.KeyPoint], np.ndarray]]:
    """Extract OpenCV ORB features from an image"""
    try:
        # Read image
        img = cv2.imread(image_path)
        if img is None:
            logger.error(f"Failed to read image: {image_path}")
            return None
            
        # Convert to grayscale
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        
        # Detect keypoints and compute descriptors
        keypoints, descriptors = orb.detectAndCompute(gray, None)
        
        if descriptors is None or len(keypoints) < 10:
            logger.warning(f"Not enough features found in image: {image_path}")
            return None
            
        return keypoints, descriptors
        
    except Exception as e:
        logger.error(f"Error computing OpenCV features: {str(e)}")
        return None

def compare_images_opencv(query_features: Tuple[List[cv2.KeyPoint], np.ndarray],
                        target_features: Tuple[List[cv2.KeyPoint], np.ndarray]) -> float:
    """Compare two images using OpenCV feature matching"""
    try:
        # Create feature matcher
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        
        # Convert descriptors to correct type
        query_desc = np.array(query_features[1], dtype=np.uint8)
        target_desc = np.array(target_features[1], dtype=np.uint8)
        
        # Ensure 2D arrays
        if len(query_desc.shape) == 1:
            query_desc = query_desc.reshape(1, -1)
        if len(target_desc.shape) == 1:
            target_desc = target_desc.reshape(1, -1)
        
        # Match descriptors
        matches = bf.match(query_desc, target_desc)
        
        # Sort matches by distance
        matches = sorted(matches, key=lambda x: x.distance)
        
        # Calculate similarity score
        good_matches = [m for m in matches if m.distance < 50]  # Adjust threshold as needed
        similarity = len(good_matches) / max(len(query_features[0]), len(target_features[0]))
        
        return min(1.0, similarity * 2)  # Normalize to 0-1 range
        
    except Exception as e:
        logger.error(f"Error comparing images with OpenCV: {str(e)}")
        return 0.0

def find_similar_images_opencv(query_image_path: str,
                             target_images: List[str],
                             k: int = 5) -> List[Tuple[str, float]]:
    """Find similar images using OpenCV feature matching"""
    try:
        # Extract features from query image
        query_features = compute_opencv_features(query_image_path)
        if query_features is None:
            logger.warning("Failed to compute features for query image")
            return get_random_results(target_images, k)
            
        results = []
        for target_path in target_images:
            # Extract features from target image
            target_features = compute_opencv_features(target_path)
            if target_features is None:
                continue
                
            # Compare features
            similarity = compare_images_opencv(query_features, target_features)
            
            # Only include images with significant similarity
            if similarity > 0.3:  # Adjust threshold as needed
                results.append((target_path, similarity))
            
        # Sort by similarity and return top k
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:k]
        
    except Exception as e:
        logger.error(f"Error finding similar images with OpenCV: {str(e)}")
        return get_random_results(target_images, k)

def find_similar_images(query_features: np.ndarray, 
                       index: faiss.Index,
                       recipe_ids: List[str],
                       k: int = 5) -> List[Tuple[str, float]]:
    """Find similar images using FAISS with improved matching"""
    try:
        if index.ntotal == 0:
            return get_random_results(recipe_ids, k)
            
        # Ensure features are in correct shape and properly normalized
        query_features = query_features.reshape(1, -1).astype(np.float32)
        
        # Check for invalid values and fix them
        if np.isnan(query_features).any() or np.isinf(query_features).any():
            logger.warning("Invalid values in query features, fixing")
            query_features = np.nan_to_num(query_features, nan=0.0, posinf=1.0, neginf=-1.0)
            
        faiss.normalize_L2(query_features)
        
        # Search the index with increased k to get more candidates
        k_search = min(k * 3, index.ntotal)  # Search for more candidates than needed
        similarities, indices = index.search(query_features, k_search)
        
        # Format results with better filtering
        results = []
        exact_match_found = False
        
        # First pass: look for exact matches (very high similarity)
        for idx, sim in zip(indices[0], similarities[0]):
            if idx < len(recipe_ids):
                # Convert similarity score to percentage (0-1 range)
                similarity_score = (float(sim) + 1) / 2  # Convert from [-1,1] to [0,1]
                
                # Check for exact match (very high similarity)
                if similarity_score > 0.95:
                    exact_match_found = True
                    results.append((recipe_ids[idx], similarity_score))
        
        # If no exact match, include all results above threshold
        if not exact_match_found:
            results = []
            for idx, sim in zip(indices[0], similarities[0]):
                if idx < len(recipe_ids):
                    similarity_score = (float(sim) + 1) / 2
                    # Use a lower threshold for non-exact matches
                    if similarity_score > 0.5:  # Adjusted threshold
                        results.append((recipe_ids[idx], similarity_score))
        
        # Sort by similarity and limit to k results
        results.sort(key=lambda x: x[1], reverse=True)
        
        # If we don't have enough results, add some random ones
        min_results = 3  # Ensure we always return at least this many results
        if len(results) < min_results:
            logger.info(f"Only found {len(results)} results, adding random ones to reach {min_results}")
            # Get IDs of recipes we already have
            existing_ids = {r[0] for r in results}
            # Get random recipes excluding ones we already have
            available_ids = [rid for rid in recipe_ids if rid not in existing_ids]
            
            if available_ids:
                # Shuffle available IDs
                import random
                random.shuffle(available_ids)
                # Add random recipes with low scores until we reach min_results
                for rid in available_ids[:min_results - len(results)]:
                    results.append((rid, 0.1))  # Low score to indicate random addition
        
        return results[:k]
        
    except Exception as e:
        logger.error(f"Error searching FAISS index: {str(e)}")
        return get_random_results(recipe_ids, k)


def get_random_results(recipe_ids: List[str], k: int) -> List[Tuple[str, float]]:
    """Get random recipe IDs as fallback when search fails"""
    try:
        import random
        # Create a copy to avoid modifying the original
        available_ids = list(recipe_ids)
        # Shuffle the IDs
        random.shuffle(available_ids)
        # Return k random IDs with low scores
        return [(rid, 0.1) for rid in available_ids[:k]]
    except Exception as e:
        logger.error(f"Error getting random results: {str(e)}")
        # Last resort fallback
        return []

def batch_extract_features(image_paths: List[str], batch_size: int = 32) -> Dict[str, np.ndarray]:
    """Extract features from multiple images in batches with improved processing"""
    try:
        if not model or not processor:
            logger.error("CLIP model not initialized")
            return {}

        features_dict = {}
        for i in tqdm(range(0, len(image_paths), batch_size), desc="Extracting features"):
            batch_paths = image_paths[i:i + batch_size]
            batch_images = []
            valid_paths = []
            
            # Preprocess batch with better error handling
            for path in batch_paths:
                try:
                    # Check if file exists and is readable
                    if not os.path.exists(path) or not os.access(path, os.R_OK):
                        logger.warning(f"Image file not accessible: {path}")
                        continue
                        
                    # Open and validate image
                    image = Image.open(path)
                    if image.mode != "RGB":
                        image = image.convert("RGB")
                    
                    # Check for minimum image dimensions
                    if image.width < 50 or image.height < 50:
                        logger.warning(f"Image too small: {path} ({image.width}x{image.height})")
                        continue
                        
                    batch_images.append(image)
                    valid_paths.append(path)
                except Exception as e:
                    logger.warning(f"Error loading image {path}: {str(e)}")
                    continue
            
            if not batch_images:
                continue
                
            # Process batch with improved error handling
            try:
                # Process images with CLIP processor
                inputs = processor(images=batch_images, return_tensors="pt", padding=True)
                inputs = inputs.to(device)
                
                with torch.no_grad():
                    # Extract features
                    batch_features = model.get_image_features(**inputs)
                    
                    # Check for invalid values
                    if torch.isnan(batch_features).any() or torch.isinf(batch_features).any():
                        logger.warning(f"Invalid feature values detected in batch")
                        # Process images individually to avoid losing the entire batch
                        for idx, (path, image) in enumerate(zip(valid_paths, batch_images)):
                            try:
                                single_input = processor(images=image, return_tensors="pt").to(device)
                                single_features = model.get_image_features(**single_input)
                                
                                if not torch.isnan(single_features).any() and not torch.isinf(single_features).any():
                                    # Normalize and store valid features
                                    single_features = single_features / single_features.norm(dim=-1, keepdim=True)
                                    features_dict[path] = single_features.cpu().numpy().astype(np.float32).flatten()
                            except Exception as e:
                                logger.warning(f"Error processing individual image {path}: {str(e)}")
                        continue
                    
                    # Normalize features properly
                    feature_norms = batch_features.norm(dim=-1, keepdim=True)
                    valid_indices = feature_norms.flatten() > 0  # Avoid division by zero
                    
                    # Normalize and convert to numpy
                    batch_features = batch_features / feature_norms
                    batch_features = batch_features.cpu().numpy().astype(np.float32)
                
                # Store features for valid images
                for idx, (path, features) in enumerate(zip(valid_paths, batch_features)):
                    if idx < len(valid_indices) and valid_indices[idx]:
                        features_dict[path] = features.flatten()
                    
            except Exception as e:
                logger.error(f"Error processing batch: {str(e)}")
                continue
                
        return features_dict
        
    except Exception as e:
        logger.error(f"Error in batch feature extraction: {str(e)}")
        return {}