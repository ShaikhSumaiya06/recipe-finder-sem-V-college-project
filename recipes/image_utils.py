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

def preprocess_image(image_path: str) -> Optional[torch.Tensor]:
    """Preprocess image for CLIP model"""
    try:
        with Image.open(image_path) as image:
            if image.mode != "RGB":
                image = image.convert("RGB")
            inputs = processor(images=image, return_tensors="pt", padding=True)
            return inputs.to(device)
    except Exception as e:
        logger.error(f"Error preprocessing image {image_path}: {str(e)}")
        return None

def extract_features(image_path: str) -> Optional[np.ndarray]:
    """Extract feature vector from image using CLIP"""
    try:
        if not model or not processor:
            logger.error("CLIP model not initialized")
            return None

        # Preprocess image
        inputs = preprocess_image(image_path)
        if inputs is None:
            return None

        # Extract features
        with torch.no_grad():
            image_features = model.get_image_features(**inputs)
            # Normalize features
            image_features = image_features / image_features.norm(dim=-1, keepdim=True)
            # Convert to numpy and move to CPU if needed
            features = image_features.cpu().numpy()

        return features.flatten()

    except Exception as e:
        logger.error(f"Error extracting features: {str(e)}")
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

def find_similar_images(query_features: np.ndarray, 
                       index: faiss.Index,
                       recipe_ids: List[str],
                       k: int = 5) -> List[Tuple[str, float]]:
    """Find similar images using FAISS"""
    try:
        if index.ntotal == 0:
            return []
            
        # Ensure features are in correct shape and normalized
        query_features = query_features.reshape(1, -1)
        faiss.normalize_L2(query_features)
        
        # Search the index
        similarities, indices = index.search(query_features, min(k, index.ntotal))
        
        # Format results
        results = []
        for idx, sim in zip(indices[0], similarities[0]):
            if idx < len(recipe_ids):
                # Convert similarity score to percentage
                similarity_score = (float(sim) + 1) / 2  # Convert from [-1,1] to [0,1]
                results.append((recipe_ids[idx], similarity_score))
                
        return results
        
    except Exception as e:
        logger.error(f"Error searching FAISS index: {str(e)}")
        return []

def batch_extract_features(image_paths: List[str], batch_size: int = 32) -> Dict[str, np.ndarray]:
    """Extract features from multiple images in batches"""
    try:
        if not model or not processor:
            logger.error("CLIP model not initialized")
            return {}

        features_dict = {}
        for i in tqdm(range(0, len(image_paths), batch_size), desc="Extracting features"):
            batch_paths = image_paths[i:i + batch_size]
            batch_images = []
            valid_paths = []
            
            # Preprocess batch
            for path in batch_paths:
                try:
                    image = Image.open(path).convert("RGB")
                    batch_images.append(image)
                    valid_paths.append(path)
                except Exception as e:
                    logger.warning(f"Error loading image {path}: {str(e)}")
                    continue
            
            if not batch_images:
                continue
                
            # Process batch
            try:
                inputs = processor(images=batch_images, return_tensors="pt", padding=True)
                inputs = inputs.to(device)
                
                with torch.no_grad():
                    batch_features = model.get_image_features(**inputs)
                    batch_features = batch_features / batch_features.norm(dim=-1, keepdim=True)
                    batch_features = batch_features.cpu().numpy()
                
                # Store features
                for path, features in zip(valid_paths, batch_features):
                    features_dict[path] = features.flatten()
                    
            except Exception as e:
                logger.error(f"Error processing batch: {str(e)}")
                continue
                
        return features_dict
        
    except Exception as e:
        logger.error(f"Error in batch feature extraction: {str(e)}")
        return {} 