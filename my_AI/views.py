from dotenv import load_dotenv
import os

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render, get_object_or_404
from django.http import JsonResponse
from django.utils import timezone
from google.genai import types
from google import genai
from django.views.decorators.http import require_POST

from .forms import RegisterForm, ModelSelectionForm
from .models import Chat, ChatMessage

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))


def register(request):
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("ask")
    else:
        form = RegisterForm()
    return render(request, "my_AI/register.html", {"form": form})


def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username", "")
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect("ask")
        return render(request, "my_AI/login.html", {
            "error": "Неверный логин или пароль"
        })
    return render(request, "my_AI/login.html")


@login_required
def logout_view(request):
    if request.method == "POST":
        logout(request)
    return redirect("login")


@login_required
def gemini_view(request, chat_id=None):
    chats = Chat.objects.filter(user=request.user)
    if chat_id is None:
        chat = chats.first()
        if chat is None:
            chat = Chat.objects.create(user=request.user, title="Новый чат")
        return redirect("chat_detail", chat_id=chat.id)

    chat = get_object_or_404(chats, id=chat_id)
    error = None

    messages = ChatMessage.objects.filter(
        chat=chat, user=request.user
    ).order_by("created_at", "id")

    selected_model = request.session.get(
        "selected_model", "gemini-3.5-flash-lite"
    )
    model_form = ModelSelectionForm(initial={"model": selected_model})

    return render(request, "my_AI/ask.html", {
        "chats": chats,
        "active_chat": chat,
        "messages": messages,
        "error": error,
        "model_form": model_form,
        "selected_model": selected_model,
    })


@login_required
@require_POST
def select_model(request):
    form = ModelSelectionForm(request.POST)

    if form.is_valid():
        selected_model = form.cleaned_data["model"]

        request.session["selected_model"] = selected_model

        return JsonResponse({
            "success": True,
            "model": selected_model
        })

    return JsonResponse({
        "success": False,
        "errors": form.errors
    }, status=400)


@login_required
def send_message(request, chat_id):
    if request.method != "POST":
        return JsonResponse({"error": "Метод не поддерживается."}, status=405)

    chat = get_object_or_404(Chat, id=chat_id, user=request.user)
    prompt = request.POST.get("prompt", "").strip()
    if not prompt:
        return JsonResponse({"error": "Сообщение не может быть пустым."}, status=400)

    # Выбранная модель проверяется по разрешённому списку.
    model_form = ModelSelectionForm({"model": request.POST.get(
        "model", request.session.get("selected_model", "gemini-3.5-flash-lite")
    )})
    if not model_form.is_valid():
        return JsonResponse({"error": "Выбрана неизвестная модель."}, status=400)

    selected_model = model_form.cleaned_data["model"]
    request.session["selected_model"] = selected_model

    try:
        history = ChatMessage.objects.filter(
            chat=chat, user=request.user
        ).order_by("created_at", "id")

        contents = []

        for message in history:
            contents.append(types.Content(
                role="user",
                parts=[types.Part.from_text(text=message.prompt)]
            ))
            contents.append(types.Content(
                role="model",
                parts=[types.Part.from_text(text=message.answer)]
            ))

        contents.append(types.Content(
            role="user",
            parts=[types.Part.from_text(text=prompt)]
        ))

        response = client.models.generate_content(
            model=selected_model,
            contents=contents
        )
        answer = response.text
        if not answer:
            return JsonResponse({"error": "Gemini вернул пустой ответ."}, status=502)

        with transaction.atomic():
            ChatMessage.objects.create(
                chat=chat,
                user=request.user,
                prompt=prompt,
                answer=answer
            )
            if chat.title == "Новый чат":
                chat.title = prompt[:45].strip()
                if len(prompt) > 45:
                    chat.title += "…"
            chat.updated_at = timezone.now()
            chat.save(update_fields=["title", "updated_at"])

        return JsonResponse({"answer": answer, "chat_title": chat.title})
    except Exception as exc:
        return JsonResponse({"error": f"Ошибка Gemini: {exc}"}, status=502)


@login_required
def new_chat(request):
    if request.method == "POST":
        chat = Chat.objects.create(user=request.user, title="Новый чат")
        return redirect("chat_detail", chat_id=chat.id)
    return redirect("ask")


@login_required
def delete_chat(request, chat_id):
    if request.method == "POST":
        chat = get_object_or_404(Chat, id=chat_id, user=request.user)
        chat.delete()
    return redirect("ask")


@login_required
def ask_delete(request, pk):
    if request.method == "POST":
        message = get_object_or_404(
            ChatMessage, id=pk, user=request.user
        )
        chat_id = message.chat_id
        message.delete()
        return redirect("chat_detail", chat_id=chat_id)
    return redirect("ask")
