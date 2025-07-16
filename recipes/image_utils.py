import torch
import clip
import faiss
import numpy as np
from PIL import Image
import logging
from pathlib import Path
import os
from django.conf import settings
from typing import List, Tuple, Optional

logger = logging.getLogger(__name__)

# Initialize CLIP model
try:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, preprocess = clip.load("ViT-B/32", device=device)
    logger.info(f"Successfully loaded CLIP model on {device}")
except Exception as e:
    logger.error(f"Error loading CLIP model: {str(e)}")
    model = None
    preprocess = None

# Initialize FAISS index
FEATURE_DIMENSION = 512  # CLIP ViT-B/32 feature dimension
index = faiss.IndexFlatIP(FEATURE_DIMENSION)  # Inner product index for cosine similarity

def extract_features(image_path: str) -> Optional[np.ndarray]:
    """Extract feature vector from image using CLIP"""
    try:
        if not model or not preprocess:
            logger.error("CLIP model not initialized")
            return None

        # Open and preprocess image
        with Image.open(image_path) as image:
            image = image.convert("RGB")
            image_input = preprocess(image).unsqueeze(0).to(device)
        
        # Extract features
        with torch.no_grad():
            image_features = model.encode_image(image_input)
            # Normalize features
            image_features /= image_features.norm(dim=-1, keepdim=True)
            # Convert to numpy and move to CPU if needed
            features = image_features.cpu().numpy()
            
        return features.flatten()
        
    except Exception as e:
        logger.error(f"Error extracting features: {str(e)}")
        return None

def build_faiss_index(feature_vectors: List[np.ndarray]) -> faiss.Index:
    """Build FAISS index from feature vectors"""
    try:
        # Create a new index
        new_index = faiss.IndexFlatIP(FEATURE_DIMENSION)
        
        # Add vectors to index
        if feature_vectors:
            vectors = np.stack(feature_vectors)
            new_index.add(vectors)
            
        return new_index
    except Exception as e:
        logger.error(f"Error building FAISS index: {str(e)}")
        return faiss.IndexFlatIP(FEATURE_DIMENSION)

def find_similar_images(query_features: np.ndarray, 
                       index: faiss.Index,
                       recipe_ids: List[str],
                       k: int = 5) -> List[Tuple[str, float]]:
    """Find similar images using FAISS"""
    try:
        if index.ntotal == 0:
            return []
            
        # Ensure features are in correct shape
        query_features = query_features.reshape(1, -1)
        
        # Search the index
        similarities, indices = index.search(query_features, min(k, index.ntotal))
        
        # Format results
        results = []
        for idx, sim in zip(indices[0], similarities[0]):
            if idx < len(recipe_ids):
                results.append((recipe_ids[idx], float(sim)))
                
        return results
        
    except Exception as e:
        logger.error(f"Error searching FAISS index: {str(e)}")
        return []

def compute_similarity(query_features: np.ndarray, stored_features: np.ndarray) -> float:
    """Compute cosine similarity between two feature vectors"""
    try:
        if query_features is None or stored_features is None:
            return 0.0
            
        # Normalize features
        query_features = query_features / np.linalg.norm(query_features)
        stored_features = stored_features / np.linalg.norm(stored_features)
        
        # Compute similarity
        similarity = np.dot(query_features, stored_features)
        return float(similarity)
        
    except Exception as e:
        logger.error(f"Error computing similarity: {str(e)}")
        return 0.0

def extract_text_features(text: str) -> Optional[np.ndarray]:
    """Extract features from text using CLIP"""
    try:
        if not model:
            logger.error("CLIP model not initialized")
            return None

        # Tokenize and encode text
        text_tokens = clip.tokenize([text]).to(device)
        
        with torch.no_grad():
            text_features = model.encode_text(text_tokens)
            # Normalize features
            text_features /= text_features.norm(dim=-1, keepdim=True)
            # Convert to numpy and move to CPU if needed
            features = text_features.cpu().numpy()
            
        return features.flatten()
        
    except Exception as e:
        logger.error(f"Error extracting text features: {str(e)}")
        return None 