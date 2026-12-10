from fastapi import (
    FastAPI,
    HTTPException,
    Request,
    UploadFile,
    Form,
    Depends
    )
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from src.database import (
    create_task,
    get_all_tasks, 
    get_task, 
    update_task, 
    delete_task,
    create_user,
    verify_password,
    get_user,
    create_document,
    get_all_documents,
    create_conversation,
    get_document,
    get_conversation,
    get_messages,
    add_message
    )
from src.schemas import (
    TaskRequest,
    TaskResponse,
    UserRequest,
    UserResponse,
    DocumentResponse,
    AskRequest,
    AskResponse,
    ConversationResponse,
    ConversationRequest,
    MessageResponse,
    ChatResponse,
    ChatRequest,
    Source
)
from src.auth import(
    create_access_token,
    get_current_user
)
import logging
from src.processing import extract_text, chunk_text
from src.vector_store import add_chunks, search_chunks
from src.llm import (
    build_context,
    generate_answer,
    trim_history,
    generate_chat_reply
    )
logger = logging.getLogger(__name__)


app = FastAPI(
    title="Smart Workspace Assistant API",
    description="REST API untuk mengelola task per-user, dengan autentikasi JWT.",
    version="2.0.0"
)

MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_HISTORY_TOKENS = 2000

@app.exception_handler(Exception)
def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail":"Something went wrong. Please try again later."}
    )

@app.get("/")
def root():
    """Endpoint dasar untuk mengecek API berjalan."""
    return{
        "message":"Smart Workspace Assistant API"
}

@app.get("/about")
def about():
    """Menampilkan info nama dan versi API."""
    return{
        "project": "Smart Workspace Assistant API",
        "version": "2.0.0"
    }

@app.post("/users", response_model=UserResponse)
def create_user_endpoint(user_request: UserRequest):
    """Daftarkan user baru dengan username unik."""
    try:
        user = create_user(
            user_request.username,
            user_request.password,
            user_request.email
        )
        return user
    except IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Username already exists"
        )

@app.post("/login")
def login(username: str = Form(),
          password : str = Form()):
    """Login user dan menghasilkan JWT access token."""
    user = get_user(username)

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password"
        )

    if not verify_password(password, user.password):
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password"
        )

    token = create_access_token(user.username)

    return {
        "access_token": token,
        "token_type": "bearer"
    }
    
@app.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task_endpoint(task_id: int, current_user = Depends(get_current_user)):
    """Ambil detail satu task berdasarkan ID, jika milik user yang login."""
    task = get_task(task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found"
        )

    if task.user_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Not authorized to access this task"
        )
    return task

@app.get("/search")
def search(keyword:str):
    """Endpoint pencarian (Masih dalam pengembangan)."""
    return{
        "keyword": keyword
    }

@app.post("/tasks", response_model=TaskResponse)
def create_task_endpoint(task_request:TaskRequest, current_user = Depends(get_current_user)):
    """Buat task baru untuk user yang sedang login."""
    task = create_task(task_request.title, current_user.id)
    return task

@app.get("/tasks", response_model=list[TaskResponse])
def get_all_task_endpoint(current_user = Depends(get_current_user)):
    """Ambil semua task milik user yang sedang login."""
    return get_all_tasks(current_user.id)


@app.put("/tasks/{task_id}", response_model=TaskResponse)
def update_task_endpoint(task_id: int, task_request:TaskRequest, current_user = Depends(get_current_user)):
    """Perbarui judul task, hanya jika milik user yang login."""
    task = get_task(task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found"
        )

    if task.user_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Not authorized to access this task"
        )
    updated_task = update_task(task_id, task_request.title)
    return updated_task

@app.delete("/tasks/{task_id}", response_model=TaskResponse)
def delete_task_endpoint(task_id: int, current_user = Depends(get_current_user)):
    """Hapus task, hanya jika milik user yang login."""
    task = get_task(task_id)

    if task is None:
        raise HTTPException(
            status_code = 404,
            detail = "Task not found"
        )

    if task.user_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Not authorized to access this task"
        )

    deleted_task = delete_task(task_id)

    return deleted_task

@app.post("/documents", response_model=DocumentResponse)
def post_document_endpoint(file: UploadFile, current_user = Depends(get_current_user)):
    """pengguna login upload file, teksnya diekstrak dan disimpan atas nama dia."""

    contents = file.file.read()
    size = len(contents)

    if size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail="Maximum file is 5 MB."
        )
    try:
        text = extract_text(contents, file.content_type)
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )

    current_user_documents = create_document(
        file_name=file.filename,
        content_type=file.content_type,
        text=text,
        user_id=current_user.id,
    )

    chunks=chunk_text(text)

    try:
        add_chunks(
            current_user.id,
            current_user_documents.id,
            current_user_documents.file_name,
            chunks

        )
    except Exception:
        logger.exception("Document indexing failed.")

    return current_user_documents

@app.get("/documents", response_model=list[DocumentResponse])
def get_all_documents_endpoint(current_user = Depends(get_current_user)):
    return get_all_documents(current_user.id)

@app.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document_endpoint(document_id: int, current_user = Depends(get_current_user)):
    document = get_document(document_id)

    if document is None or document.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )
    return document

@app.post("/ask", response_model=AskResponse)
def ask(ask_request: AskRequest, current_user = Depends(get_current_user)):
    try:
        chunks = search_chunks(current_user.id, ask_request.question, 3)

        if not chunks:
            return AskResponse(
                answer= "I don't know based on your documents.",  
                sources=[]
            )

        context = build_context(chunks)
        answer = generate_answer(ask_request.question, context)
        sources = []
        seen = set()
    
        for chunk in chunks:
            if chunk["document_id"] not in seen:
                seen.add(chunk["document_id"])
                sources.append(
                    Source(
                        file_name=chunk["file_name"],
                        document_id=chunk["document_id"]
                    )
                    
                )
        return AskResponse (answer=answer, sources=sources)
    except Exception:
        logger.exception("Failed to generate an answer.")
        raise HTTPException(
            status_code= 502,
            detail="Failed to generate an answer."
        )

@app.post("/conversations", response_model=ConversationResponse)
def post_conversations_endpoint(conversation_request: ConversationRequest, current_user = Depends(get_current_user)):
    conversation = create_conversation(current_user.id, conversation_request.title)
    return conversation

@app.get("/conversations/{conversation_id}/messages", response_model=list[MessageResponse])
def get_conversations_endpoint(conversation_id: int, current_user = Depends(get_current_user)):
    conversation = get_conversation(conversation_id)

    if conversation is None or conversation.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found."
        )
    return get_messages(conversation_id)

@app.post("/chat", response_model=ChatResponse)
def post_conversation_without_rag_endpoint(chat_request: ChatRequest, current_user = Depends(get_current_user)):
    conversation = get_conversation(chat_request.conversation_id)

    if conversation is None or conversation.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found."
        )
    
    history = [
        {"role": m.role, "content": m.content}
               for m in get_messages(chat_request.conversation_id)
    ]

    history = trim_history(history, MAX_HISTORY_TOKENS)

    history.append({"role": "user", "content": chat_request.message})

    try:
        chunks = search_chunks(current_user.id, chat_request.message, 3)
        context = build_context(chunks)
        reply = generate_chat_reply(history, context)

        sources = []
        seen = set()

        for chunk in chunks:
            if chunk["document_id"] not in seen:
                seen.add(chunk["document_id"])
                sources.append(
                    Source(
                        file_name=chunk["file_name"],
                        document_id=chunk["document_id"]
                    )
                )

    except Exception:
        logger.exception("Failed to generate a reply.")
        raise HTTPException(
            status_code=502,
            detail="Failed to generate a reply."
        )
    
    add_message(chat_request.conversation_id, "user", chat_request.message)
    add_message(chat_request.conversation_id, "assistant", reply)

    return ChatResponse(
        reply=reply,
        sources=sources
    )
