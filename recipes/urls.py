from django.urls import path
from . import views

urlpatterns = [
    path('create-recipe/', views.recipes, name='create-recipe'),
    path('search/', views.advanced_search, name='search'),
    path('image-search/', views.image_search, name='image-search'),
    path('<uuid:id>/', views.handle_recipe_pages, name='recipe'),
    path('update/<uuid:id>/', views.update_recipe, name='update-recipe'),
    path('delete/<uuid:id>/', views.delete_recipe, name='delete-recipe'),
    path('main-ingredients/', views.get_main_ingredients, name='main-ingredients'),
    path('recipe-types/', views.get_recipe_types, name='recipe-types'),
    path('cuisines/', views.get_cuisines, name='cuisines'),
    path('main-ingredients/<uuid:id>/', views.handle_main_ingredients, name='main-ingredient'),
    path('recipe-types/<uuid:id>/', views.handle_recipe_types, name='recipe-type'),
    path('cuisines/<uuid:id>/', views.handle_cuisines, name='cuisine'),

    path('image-search/', views.recipe_image_search, name='recipe_image_search'),
    path('search-by-image/', views.search_recipes_by_image, name='search_recipes_by_image'),
    path('recipe/<uuid:recipe_id>/', views.recipe_detail, name='recipe_detail'),
    path('admin/extract-features/', views.extract_all_features, name='extract_all_features'),
]
