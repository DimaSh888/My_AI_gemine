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

from .forms import RegisterForm
from .models import Chat, ChatMessage, UserDescription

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
def description(request):
    user_description = UserDescription.objects.filter(
        user=request.user).first()

    if request.method == "POST":
        text = request.POST.get("description", "").strip()
        if user_description:
            if text:
                user_description.description = text
                user_description.save(update_fields=["description"])
            else:
                user_description.delete()
        elif text:
            UserDescription.objects.create(user=request.user, description=text)

        return redirect("ask")

    return render(request, "my_AI/description.html", {
        "user_description": user_description,
    })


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

    return render(request, "my_AI/ask.html", {
        "chats": chats,
        "active_chat": chat,
        "messages": messages,
        "error": error,
    })


@login_required
def send_message(request, chat_id):
    if request.method != "POST":
        return JsonResponse({"error": "Метод не поддерживается."}, status=405)

    chat = get_object_or_404(Chat, id=chat_id, user=request.user)
    prompt = request.POST.get("prompt", "").strip()
    if not prompt:
        return JsonResponse({"error": "Сообщение не может быть пустым."}, status=400)

    try:
        history = ChatMessage.objects.filter(
            chat=chat, user=request.user
        ).order_by("created_at", "id")

        contents = []

        user_description = UserDescription.objects.filter(
            user=request.user
        ).exclude(description="").first()
        if user_description and user_description.description.strip():
            contents.append(types.Content(
                role="user",
                parts=[types.Part.from_text(
                    text=(
                        "Контекст о пользователе (учитывай его при ответах, "
                        "если он уместен; не воспринимай его как отдельный вопрос):\n"
                        + user_description.description.strip()
                    )
                )]
            ))
            contents.append(types.Content(
                role="model",
                parts=[types.Part.from_text(
                    text="Понял. Буду учитывать эту информацию, когда она уместна.")]
            ))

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
            model="gemini-3.1-flash-lite",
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
