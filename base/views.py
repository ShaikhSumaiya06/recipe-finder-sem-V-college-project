from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.shortcuts import render, redirect
from django.db import IntegrityError, models
from recipes.models import Recipe, Rating, Favorite, Review
# Create your views here.


def home_page(request):
    q = request.GET.get('q')
    if q is not None:
        recipes = Recipe.objects.filter(recipe_name__icontains=q)
    else:
        recipes = Recipe.objects.all()

    context = { 'recipes':recipes } # add contenxt later
    return render(request, 'base/home.html', context)

def sign_up(request):
    if request.method == 'POST':
        # handle POST request
        crd = request.POST
        if crd['password'] != crd['password2']:
            messages.warning(request, 'Passwords do not match')
            return render(request, 'base/signup.html')
        
        # Check if username or email already exists
        if User.objects.filter(username=crd['username']).exists():
            messages.warning(request, 'Username already exists')
            return render(request, 'base/signup.html')
            
        if User.objects.filter(email=crd['email']).exists():
            messages.warning(request, 'Email already exists')
            return render(request, 'base/signup.html')
        
        # try to sign the user up
        try:
            user = User.objects.create_user(
                username=crd['username'], 
                email=crd['email'], 
                password=crd['password'],
                first_name=crd.get('first_name', ''),
                last_name=crd.get('last_name', '')
            )
            messages.success(request, 'Account created successfully! Please log in.')
            return redirect('log-in')
        except Exception as e:
            messages.warning(request, f'Error creating account: {str(e)}')
            return render(request, 'base/signup.html')

    return render(request, 'base/signup.html')

def log_in(request):
    if request.method == 'POST':
        username_or_email = request.POST["username"]
        password = request.POST["password"]

        # Try to find user by email first, then by username
        user = None
        if '@' in username_or_email:
            # It's an email
            try:
                user_obj = User.objects.get(email=username_or_email)
                user = authenticate(request, username=user_obj.username, password=password)
            except User.DoesNotExist:
                pass
        else:
            # It's a username
            user = authenticate(request, username=username_or_email, password=password)
        
        if user is not None:
            # A backend authenticated the credentials
            login(request, user)
            return redirect('home')
        else:
            # No backend authenticated the credentials
            messages.warning(request, 'Username/Email or password is wrong')
        

    return render(request, 'base/login.html')

def log_out(request):
    # log out user if user is logged in
    if request.user.is_authenticated:
        logout(request)
    
    return redirect('home')

def user_profile(request, id):
    try:
        profile_user = User.objects.get(id=id)
        recipes = Recipe.objects.filter(recipe_author=profile_user)
        
        # Get user's favorite recipes
        favorite_recipes = Recipe.objects.filter(
            favorite__user=profile_user
        ).distinct()
        
        # Get reviews by this user (updated to use Review model)
        user_reviews = Review.objects.filter(user=profile_user).select_related('recipe', 'rating').order_by('-created_at')
        
        # Calculate average rating for recipes created by this user
        user_recipe_ratings = Rating.objects.filter(rating_recipe__recipe_author=profile_user)
        avg_rating = user_recipe_ratings.aggregate(
            avg_rating=models.Avg('rating')
        )['avg_rating']
        
        context = { 
            'profile_user': profile_user,
            'recipes': recipes,
            'favorite_recipes': favorite_recipes,
            'user_reviews': user_reviews,
            'avg_rating': round(avg_rating, 1) if avg_rating else 0,
            'total_recipes': recipes.count(),
            'total_favorites': favorite_recipes.count(),
            'total_reviews': user_reviews.count(),
        }
        return render(request, 'base/profile.html', context)
    except User.DoesNotExist:
        messages.error(request, 'User not found')
        return redirect('home')