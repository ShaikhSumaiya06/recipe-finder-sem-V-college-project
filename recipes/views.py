from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Q, Avg
from .models import MainIngredient, Cuisine, PrepTime, Type, Recipe, Allergen, UserAllergen, ImageSearchQuery, Rating, Favorite, Review
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
import json
import logging
import os
from PIL import Image
import io
import tempfile
from django.utils import timezone
import uuid
from .utils import RecipeImageSearchEngine

logger = logging.getLogger(__name__)

def recipes(request):
     # check if user is authenticated
    if not request.user.is_authenticated:
        # user is not logged in
        return redirect('log-in') # redirect to login page
        
    main_ingredients = MainIngredient.objects.all()
    recipe_types = Type.objects.all()
    prep_times = PrepTime.objects.all()
    cuisines = Cuisine.objects.all()
    allergens = Allergen.objects.all()

    context = {
        'main_ingredients': main_ingredients,
        'recipe_types': recipe_types,
        'prep_times': prep_times,
        'cuisines': cuisines,
        'allergens': allergens
    }
    if request.method == 'POST':
        form = request.POST
        files = request.FILES
        
        # add recipe logic...
        recipe = Recipe(
            recipe_name=form['recipe-name'],
            recipe_description=form.get('recipe-description', ''),
            recipe_method=form.get('recipe-method', ''),
            recipe_ingredients=form.get('recipe-ingredients', ''),
            recipe_image=files.get('recipe-image'),
            recipe_author=request.user
        )
        
        # Handle foreign keys
        if form.get('recipe-cuisine'):
            recipe.recipe_cuisine_id = form['recipe-cuisine']
        if form.get('recipe-type'):
            recipe.recipe_type_id = form['recipe-type']
        if form.get('recipe-main-ingredient'):
            recipe.recipe_main_ingredient_id = form['recipe-main-ingredient']
        if form.get('recipe-prep-time'):
            recipe.recipe_prep_time_id = form['recipe-prep-time']
        
        try:
            recipe.save()
            messages.success(request, 'Recipe created successfully!')
            return redirect('recipe', id=recipe.id)
        except Exception as e:
            messages.error(request, f'Error creating recipe: {str(e)}')
    
    return render(request, 'recipes/create_recipe.html', context)

def advanced_search(request):
    main_ingredients = MainIngredient.objects.all()
    recipe_types = Type.objects.all()
    prep_times = PrepTime.objects.all()
    cuisines = Cuisine.objects.all()
    allergens = Allergen.objects.all()
    
    # Get user's allergens if logged in
    user_allergens = []
    if request.user.is_authenticated:
        user_allergens = [ua.allergen.id for ua in UserAllergen.objects.filter(user=request.user)]

    if request.method == 'POST':
        form = request.POST
        recipes = Recipe.objects.filter(
            Q(recipe_name__icontains=form['recipe_name']) &
            Q(recipe_description__icontains=form['recipe_description']) &
            Q(recipe_main_ingredient__ingredient_name__icontains=form['main_ingredient']) &
            Q(recipe_cuisine__cuisine_name__icontains=form['cuisine']) &
            Q(recipe_type__type_name__icontains=form['recipe_type']) & 
            Q(recipe_prep_time__prep_time__icontains=form['prep_time'])  
        )
        
        # Filter out recipes with selected allergens
        allergen_ids = form.getlist('allergens')
        if allergen_ids:
            # Get the allergen names for text search
            allergen_names = Allergen.objects.filter(id__in=allergen_ids).values_list('name', flat=True)
            
            # Create Q objects for each allergen to check marked allergens
            allergen_q = Q(allergens__id__in=allergen_ids)
            
            # Create Q objects for each allergen name to check in text fields
            for allergen_name in allergen_names:
                # Check recipe name
                allergen_q |= Q(recipe_name__icontains=allergen_name)
                # Check recipe description
                allergen_q |= Q(recipe_description__icontains=allergen_name)
                # Check recipe ingredients
                allergen_q |= Q(recipe_ingredients__icontains=allergen_name)
                
                # Also check for common variations of allergen names
                if allergen_name.lower() == "milk":
                    allergen_q |= Q(recipe_ingredients__icontains="dairy")
                    allergen_q |= Q(recipe_ingredients__icontains="cream")
                    allergen_q |= Q(recipe_ingredients__icontains="butter")
                    allergen_q |= Q(recipe_ingredients__icontains="cheese")
                elif allergen_name.lower() == "eggs":
                    allergen_q |= Q(recipe_ingredients__icontains="egg")
                    allergen_q |= Q(recipe_ingredients__icontains="mayonnaise")
                elif allergen_name.lower() == "wheat":
                    allergen_q |= Q(recipe_ingredients__icontains="flour")
                    allergen_q |= Q(recipe_ingredients__icontains="bread")
                    allergen_q |= Q(recipe_ingredients__icontains="pasta")
                elif allergen_name.lower() == "tree nuts":
                    allergen_q |= Q(recipe_ingredients__icontains="almond")
                    allergen_q |= Q(recipe_ingredients__icontains="cashew")
                    allergen_q |= Q(recipe_ingredients__icontains="walnut")
                    allergen_q |= Q(recipe_ingredients__icontains="pecan")
                    allergen_q |= Q(recipe_ingredients__icontains="pistachio")
                elif allergen_name.lower() == "shellfish":
                    allergen_q |= Q(recipe_ingredients__icontains="shrimp")
                    allergen_q |= Q(recipe_ingredients__icontains="crab")
                    allergen_q |= Q(recipe_ingredients__icontains="lobster")
                    allergen_q |= Q(recipe_ingredients__icontains="prawn")
                elif allergen_name.lower() == "fish":
                    allergen_q |= Q(recipe_ingredients__icontains="salmon")
                    allergen_q |= Q(recipe_ingredients__icontains="tuna")
                    allergen_q |= Q(recipe_ingredients__icontains="cod")
                    allergen_q |= Q(recipe_ingredients__icontains="fish sauce")
                elif allergen_name.lower() == "soy":
                    allergen_q |= Q(recipe_ingredients__icontains="soya")
                    allergen_q |= Q(recipe_ingredients__icontains="tofu")
                    allergen_q |= Q(recipe_ingredients__icontains="soy sauce")
                    allergen_q |= Q(recipe_ingredients__icontains="edamame")
                
            # Exclude recipes that match any of the allergen conditions
            recipes = recipes.exclude(allergen_q)
            
        context = {
            'recipes': recipes,
            'msg': 'Found ' + str(len(recipes)) + ' results for your search query' 
        }
        return render(request, 'base/home.html', context)   
        
    context = {
        'main_ingredients': main_ingredients,
        'recipe_types': recipe_types,
        'prep_times': prep_times,
        'cuisines': cuisines,
        'allergens': allergens,
        'user_allergens': user_allergens
    }
    return render(request, 'recipes/search.html', context)

def handle_recipe_pages(request, id):
    recipe = get_object_or_404(Recipe, id=id)
    
    # Get average rating and user's rating
    avg_rating = Rating.objects.filter(rating_recipe=recipe).aggregate(avg=Avg('rating'))['avg']
    avg_rating = round(avg_rating, 1) if avg_rating else 0
    
    user_rating = None
    is_favorite = False
    user_review = None
    
    if request.user.is_authenticated:
        user_rating_obj = Rating.objects.filter(rated_user=request.user, rating_recipe=recipe).first()
        user_rating = user_rating_obj.rating if user_rating_obj else None
        is_favorite = Favorite.objects.filter(user=request.user, recipe=recipe).exists()
        user_review = Review.objects.filter(user=request.user, recipe=recipe).first()
    
    # Get all reviews for this recipe
    reviews = Review.objects.filter(recipe=recipe).select_related('user', 'rating').order_by('-created_at')
    
    # Handle POST requests for rating, reviews, and favorites
    if request.method == 'POST':
        if not request.user.is_authenticated:
            messages.error(request, 'You must be logged in to rate or favorite recipes.')
            return redirect('log-in')
        
        action = request.POST.get('action')
        
        if action == 'rate':
            rating_value = int(request.POST.get('rating', 0))
            review_text = request.POST.get('review', '').strip()
            
            if 1 <= rating_value <= 5:
                # Create or update rating
                rating_obj, created = Rating.objects.get_or_create(
                    rated_user=request.user, 
                    rating_recipe=recipe,
                    defaults={'rating': rating_value}
                )
                if not created:
                    rating_obj.rating = rating_value
                    rating_obj.save()
                
                # Create or update review
                if review_text:
                    review_obj, review_created = Review.objects.get_or_create(
                        user=request.user,
                        recipe=recipe,
                        defaults={
                            'rating': rating_obj,
                            'review_text': review_text
                        }
                    )
                    if not review_created:
                        review_obj.review_text = review_text
                        review_obj.rating = rating_obj
                        review_obj.save()
                        messages.success(request, 'Your review has been updated!')
                    else:
                        messages.success(request, 'Thank you for your review!')
                else:
                    messages.success(request, f'You rated this recipe {rating_value} stars!')
            else:
                messages.error(request, 'Invalid rating value.')
        
        elif action == 'update_review':
            review_text = request.POST.get('review', '').strip()
            if user_review and review_text:
                user_review.review_text = review_text
                user_review.save()
                messages.success(request, 'Your review has been updated!')
            else:
                messages.error(request, 'Could not update review.')
        
        elif action == 'delete_review':
            if user_review:
                user_review.delete()
                messages.success(request, 'Your review has been deleted!')
            else:
                messages.error(request, 'Review not found.')
        
        elif action == 'favorite':
            favorite_obj, created = Favorite.objects.get_or_create(
                user=request.user,
                recipe=recipe,
                defaults={'date_added': timezone.now().date()}
            )
            if created:
                messages.success(request, 'Recipe added to favorites!')
            else:
                messages.info(request, 'Recipe is already in your favorites.')
        
        elif action == 'unfavorite':
            Favorite.objects.filter(user=request.user, recipe=recipe).delete()
            messages.success(request, 'Recipe removed from favorites!')
        
        return redirect('recipe', id=id)
    
    context = {
        'recipe': recipe,
        'avg_rating': avg_rating,
        'user_rating': user_rating,
        'is_favorite': is_favorite,
        'user_review': user_review,
        'reviews': reviews,
        'total_ratings': Rating.objects.filter(rating_recipe=recipe).count(),
        'total_reviews': reviews.count(),
    }
    return render(request, 'recipes/recipe.html', context)

def get_main_ingredients(request):
    main_ingredients = MainIngredient.objects.all()
    context = { 
        'objects': main_ingredients,
        'obj_type': 'main-ingredients'
    }
    return render(request, 'obj.html', context)

def get_recipe_types(request):
    recipe_types = Type.objects.all()
    context = { 
        'objects': recipe_types,
        'obj_type': 'recipe_types'
    }
    return render(request, 'obj.html', context)

def get_cuisines(request):
    cuisines = Cuisine.objects.all()
    context = { 
        'objects': cuisines,
        'obj_type': 'cuisines'
    }
    return render(request, 'obj.html', context)

def handle_main_ingredients(request, id):
    recipes = Recipe.objects.filter(recipe_main_ingredient=id)
    context = {
        'recipes': recipes,
    } 
    return render(request, 'base/home.html', context)

def handle_recipe_types(request, id):
    recipes = Recipe.objects.filter(recipe_type=id)
    context = {
        'recipes': recipes,
    } 
    return render(request, 'base/home.html', context)

def handle_cuisines(request, id):
    recipes = Recipe.objects.filter(recipe_cuisine=id)
    context = {
        'recipes': recipes,
    } 
    return render(request, 'base/home.html', context)

def update_recipe(request, id):
    recipe = Recipe.objects.get(id=id)
    
    # Check if user is recipe author or superuser
    if request.user != recipe.recipe_author and not request.user.is_superuser:
        context = {'error': 'You are not authorized to edit this recipe'}
        return render(request, 'error.html', context)
        
    main_ingredients = MainIngredient.objects.all()
    recipe_types = Type.objects.all()
    prep_times = PrepTime.objects.all()
    cuisines = Cuisine.objects.all()
    allergens = Allergen.objects.all()

    context = {
        'main_ingredients': main_ingredients,
        'recipe_types': recipe_types,
        'prep_times': prep_times,
        'cuisines': cuisines,
        'allergens': allergens,
        'recipe': recipe
    }

    if request.method == 'POST':
        try:
            form = request.POST
            recipe.recipe_name = form['recipe_name']
            recipe.recipe_method = form['recipe_method']
            recipe.recipe_ingredients = form['recipe_ingredients']
            recipe.recipe_main_ingredient =  MainIngredient.objects.get(ingredient_name = form['main_ingredient'])
            recipe.recipe_cuisine = Cuisine.objects.get(cuisine_name = form['cuisine'])
            recipe.recipe_type = Type.objects.get(type_name = form['recipe_type'])
            recipe.recipe_prep_time = PrepTime.objects.get(prep_time = form['prep_time'])

            # include optional fields if they exist
            if form['recipe_description'] != '':
                recipe.recipe_description = form['recipe_description']
            if 'recipe_image' in request.FILES:
                recipe.recipe_image = request.FILES['recipe_image']

            # Update allergens
            recipe.allergens.clear()  # Remove existing allergens
            allergen_ids = form.getlist('allergens')
            if allergen_ids:
                recipe.allergens.add(*allergen_ids)
                
            recipe.save()
            return redirect('recipe', id=id)
        except Exception as e:
            messages.warning(request, e)
            
    return render(request, 'recipes/update_recipe.html', context)

def delete_recipe(request, id):
    recipe = Recipe.objects.get(id = id)
    # Check if user is recipe author or superuser
    if request.user == recipe.recipe_author or request.user.is_superuser:
        if request.method == 'GET':
            context = { 'obj': recipe.recipe_name }
            return render(request, 'delete.html', context)

        if request.method == 'POST':
            recipe.delete()
            return redirect('home')
    else:
        context = {'error': 'You are not authorized to delete this recipe'}
        return render(request, 'error.html', context)

def image_search(request):
    """Handle image-based recipe search using OpenCV with improved matching and fallback"""
    context = {
        'error': None,
        'results': [],
        'query_image': None,
        'msg': None,
        'show_tips': False
    }

    if request.method == 'POST' and request.FILES.get('image'):
        try:
            # Validate image file
            uploaded_image = request.FILES['image']
            if not uploaded_image.content_type.startswith('image/'):
                raise ValueError("Please upload a valid image file (JPEG, PNG, etc.)")
            
            if uploaded_image.size > 5 * 1024 * 1024:  # 5MB limit
                raise ValueError("Image size should be less than 5MB")

            # Save the uploaded image temporarily
            temp_path = None
            try:
                # Create a unique temporary file name
                temp_dir = tempfile.gettempdir()
                temp_name = f"search_{uuid.uuid4().hex[:8]}.jpg"
                temp_path = os.path.join(temp_dir, temp_name)
                
                # Save uploaded image to temporary file
                with open(temp_path, 'wb') as f:
                    for chunk in uploaded_image.chunks():
                        f.write(chunk)
                
                # Create a Recipe instance to use its search method
                recipe_model = Recipe()
                similar_recipes = recipe_model.find_similar_recipes_opencv(
                    query_image_path=temp_path,
                    max_results=12
                )
                
                # Format results
                results = []
                exact_matches = 0
                
                for match in similar_recipes:
                    recipe = match['recipe']
                    score = match['score']
                    match_type = match['match_type']
                    
                    # Format score as percentage
                    score_percent = f"{score * 100:.1f}%"
                    
                    # Track exact matches
                    if match_type == 'exact':
                        exact_matches += 1
                    
                    # Create match details
                    match_details = [
                        f"Visual similarity: {score_percent}",
                        f"Recipe type: {recipe.recipe_type}",
                        f"Main ingredient: {recipe.recipe_main_ingredient}",
                        f"Cuisine: {recipe.recipe_cuisine}"
                    ]
                    
                    # Add match type information
                    if match_type == 'exact':
                        match_details.insert(0, "Exact match! This recipe looks identical to your image.")
                    elif match_type == 'similar':
                        match_details.insert(0, "This recipe looks similar to your image.")
                    elif match_type == 'random':
                        match_details.insert(0, "Showing you some recipes you might like.")
                    
                    results.append({
                        'recipe': recipe,
                        'score': score_percent,
                        'match_type': match_type,
                        'match_details': match_details
                    })
                
                # Save query image for display
                if request.user.is_authenticated:
                    search_query = ImageSearchQuery(
                        user=request.user,
                        query_image=uploaded_image
                    )
                    search_query.save()
                    query_image = search_query.query_image
                else:
                    # For anonymous users, just use the uploaded image
                    query_image = uploaded_image
                
                # Add appropriate message based on match types
                message = None
                if exact_matches > 0:
                    message = f"Found {exact_matches} exact match{'es' if exact_matches > 1 else ''}!"
                
                context.update({
                    'results': results,
                    'exact_matches': exact_matches > 0,
                    'match_message': message,
                    'query_image': query_image,
                    'msg': f'Found {len(results)} visually similar recipes'
                })
                
            finally:
                # Clean up temporary file
                try:
                    if temp_path and os.path.exists(temp_path):
                        os.remove(temp_path)
                except Exception as e:
                    logger.warning(f"Error cleaning up temporary file: {str(e)}")
            
            # Clean up old search queries
            if request.user.is_authenticated:
                try:
                    ImageSearchQuery.objects.filter(
                        user=request.user,
                        created_at__lt=timezone.now() - timezone.timedelta(hours=1)
                    ).delete()
                except Exception as e:
                    logger.error(f"Error cleaning up old queries: {str(e)}")
            
            return render(request, 'recipes/image_search_results.html', context)

        except ValueError as e:
            # Handle validation errors
            context['error'] = str(e)
            return render(request, 'recipes/image_search.html', context)
        except Exception as e:
            # Handle unexpected errors with fallback to random recipes
            logger.error(f"Error in image search: {str(e)}")
            
            # Always show results even on error
            random_recipes = Recipe.objects.order_by('?')[:12]
            results = [{
                'recipe': recipe,
                'score': "N/A",
                'match_type': 'random',
                'match_details': ["Showing you some recipes you might like."]
            } for recipe in random_recipes]
            
            context.update({
                'results': results,
                'msg': 'Showing you some recommended recipes',
                'show_tips': True,
                'error': None  # Clear the error so we show results
            })
            return render(request, 'recipes/image_search_results.html', context)

    return render(request, 'recipes/image_search.html', context)

def recipe_image_search(request):
    """Display the image search page"""
    return render(request, 'recipes/image_search.html')

@csrf_exempt
def search_recipes_by_image(request):
    """Handle image upload and return similar recipes"""
    if request.method == 'POST' and request.FILES.get('search_image'):
        try:
            uploaded_image = request.FILES['search_image']
            
            # Validate file type
            if not uploaded_image.content_type.startswith('image/'):
                return JsonResponse({
                    'status': 'error',
                    'message': 'Please upload a valid image file'
                })
            
            # Save the uploaded image temporarily
            temp_path = None
            try:
                # Create a unique temporary file name
                temp_dir = tempfile.gettempdir()
                temp_name = f"search_{uuid.uuid4().hex[:8]}.jpg"
                temp_path = os.path.join(temp_dir, temp_name)
                
                # Save uploaded image to temporary file
                with open(temp_path, 'wb') as f:
                    for chunk in uploaded_image.chunks():
                        f.write(chunk)
                
                # Create a Recipe instance to use its search method
                recipe_model = Recipe()
                similar_recipes = recipe_model.find_similar_recipes_opencv(
                    query_image_path=temp_path,
                    max_results=20
                )
                
                # Prepare response data
                results = []
                for match in similar_recipes:
                    recipe = match['recipe']
                    results.append({
                        'id': str(recipe.id),
                        'recipe_name': recipe.recipe_name,
                        'recipe_description': recipe.recipe_description[:100] + '...' if recipe.recipe_description and len(recipe.recipe_description) > 100 else recipe.recipe_description,
                        'recipe_image_url': recipe.recipe_image.url if recipe.recipe_image else None,
                        'similarity_score': round(match['score'] * 100, 2),
                        'match_type': match['match_type'],
                        'recipe_cuisine': str(recipe.recipe_cuisine) if recipe.recipe_cuisine else None,
                        'recipe_type': str(recipe.recipe_type) if recipe.recipe_type else None,
                        'prep_time': str(recipe.recipe_prep_time) if recipe.recipe_prep_time else None
                    })
                
                return JsonResponse({
                    'status': 'success',
                    'results': results,
                    'count': len(results)
                })
                
            finally:
                # Clean up temporary file
                try:
                    if temp_path and os.path.exists(temp_path):
                        os.remove(temp_path)
                except Exception as e:
                    logger.warning(f"Error cleaning up temporary file: {str(e)}")
        
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': f'An error occurred while processing your request: {str(e)}'
            })
    
    return JsonResponse({
        'status': 'error',
        'message': 'No image file provided'
    })

def recipe_detail(request, recipe_id):
    """Display individual recipe details"""
    recipe = get_object_or_404(Recipe, id=recipe_id)
    return render(request, 'recipes/recipe_detail.html', {'recipe': recipe})

def extract_all_features(request):
    """Admin view to extract features for all recipes (run once)"""
    if not request.user.is_staff:
        return JsonResponse({'status': 'error', 'message': 'Permission denied'})
    
    recipes = Recipe.objects.all()
    processed = 0
    
    for recipe in recipes:
        try:
            recipe.extract_features()
            processed += 1
        except Exception as e:
            logger.error(f"Error processing recipe {recipe.recipe_name}: {e}")
    
    return JsonResponse({
        'status': 'success',
        'message': f'Processed {processed} out of {recipes.count()} recipes'
    })
