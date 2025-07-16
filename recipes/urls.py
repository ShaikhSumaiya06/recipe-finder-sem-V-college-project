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
]
