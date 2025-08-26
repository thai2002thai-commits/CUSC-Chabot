import os
import re
import json
import time
import datetime
import bcrypt
import random
import requests
import asyncio
import aiohttp
import traceback
import mysql.connector
from typing import Union, Optional
from openai import OpenAI
from datetime import timedelta
from ldap import login_via_ldap
from mysql.connector import Error
from pydantic import BaseModel, field_validator
from starlette.status import HTTP_422_UNPROCESSABLE_ENTITY
from qdrant_client import QdrantClient
from qdrant_client.http.models import Filter, FieldCondition, MatchValue
from fastapi import Query, File, UploadFile, FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from langchain.storage import LocalFileStore
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_core.documents import Document
from langchain_qdrant import Qdrant
from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain.retrievers.multi_vector import MultiVectorRetriever
from langchain.storage._lc_store import create_kv_docstore
from langchain_core.chat_history import BaseChatMessageHistory
from langchain_community.chat_message_histories import ChatMessageHistory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain.chains.history_aware_retriever import create_history_aware_retriever
from langchain.chains.retrieval import create_retrieval_chain
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain_core.documents import Document
from langchain.schema.runnable import RunnableLambda

# ========== FUNCTIONS & CONFIG ==========

def reformat_documents_for_prompt(documents):
    new_documents = []
    for doc in documents:
        file_key = doc.metadata.get("file_key", "unknown")
        # Thêm vào đầu nội dung nhưng giữ nguyên mọi thứ khác
        new_content = f'Nội dung file số {file_key}: {doc.page_content}'
        new_doc = Document(page_content=new_content, metadata=doc.metadata.copy())
        new_documents.append(new_doc)
    return new_documents

def create_logged_stuff_documents_chain(llm, prompt):
    base_chain = create_stuff_documents_chain(llm, prompt)

    def _invoke(inputs, config=None):
        # Lấy danh sách tài liệu gốc
        raw_documents = inputs.get("context", [])

        # 🔧 Chuyển documents thành chuỗi context định dạng theo yêu cầu
        context_str = reformat_documents_for_prompt(raw_documents)

        # 🔁 Ghi đè context trong inputs để GPT thật sự nhận được context này
        inputs["context"] = context_str

        # Lấy các thông tin còn lại
        human_input = inputs.get("input", "")
        chat_history = inputs.get("chat_history", [])

        # Ghi log prompt
        try:
            if isinstance(prompt, ChatPromptTemplate):
                formatted_prompt = prompt.format(
                    context=context_str,
                    input=human_input,
                    chat_history=chat_history
                )
            else:
                formatted_prompt = str(prompt)
        except Exception as e:
            formatted_prompt = f"[Lỗi khi render prompt: {e}]"

        print("=" * 50)
        print(">>> Prompt được gửi đến GPT:")
        print(formatted_prompt)
        print("=" * 50)

        # 👇 Truyền inputs đã chỉnh context vào GPT
        return base_chain.invoke(inputs, config)

    return RunnableLambda(_invoke)

def calculate_openai_cost(model: str, usage: dict):
    pricing = {
        "gpt-4o": {"prompt": 0.005, "completion": 0.015},
        "gpt-4": {"prompt": 0.01, "completion": 0.03},
        "gpt-4-turbo": {"prompt": 0.01, "completion": 0.03},
        "gpt-3.5-turbo": {"prompt": 0.0005, "completion": 0.0015},
    }

    model = model.lower()

    for chat_model in pricing:
        if chat_model in model:
            price = pricing[chat_model]
            return (
                usage.get("prompt_tokens", 0) * price["prompt"] / 1000 +
                usage.get("completion_tokens", 0) * price["completion"] / 1000
            )
            return total_cost / 2 

    return 0.0

def log_openai_usage_mysql(username, model, endpoint, usage_dict, cost_usd):
    connection = None
    cursor = None
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()

        insert_query = """
        INSERT INTO openai_api_usage (
            username, model, endpoint, total_tokens, cost_usd, called_at
        ) VALUES (%s, %s, %s, %s, %s, %s)
        """

        total_tokens = usage_dict.get("total_tokens", 0)

        data = (
            username,
            model,
            endpoint,
            total_tokens,
            round(cost_usd, 6),
            datetime.datetime.now()
        )

        cursor.execute(insert_query, data)
        connection.commit()

    except Error as e:
        print("⚠️ Lỗi khi ghi log OpenAI usage vào MySQL:", str(e))
        traceback.print_exc()

    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()

# Parsing Prompt
PARSING_INSTRUCTION = """
    Đối với mỗi trang trong tài liệu, thực hiện các bước sau một cách chính xác và đầy đủ:

    1. **Phân tích nội dung của từng phần trên trang**:
    - Xác định các phần riêng biệt trên trang, bao gồm:
        - **Đoạn văn bản** (mỗi đoạn được phân tách bằng các đề mục hoặc cách xuống dòng rõ ràng).
        - **Bảng** (bất kỳ bảng nào xuất hiện trên trang).
        - **Hình ảnh/biểu đồ** (biểu đồ, đồ thị, sơ đồ, hoặc hình vẽ).
    - Mỗi phần sẽ được xử lý độc lập để tạo từ khóa và chủ đề.
    - ĐỪNG BỎ QUA bất kỳ thứ gì trong trang tài liệu, dù đó là đề mục hay bất kỳ thứ gì khác. Mọi thứ trong trang tài liệu đều cần được trích xuất.
    - Nếu phần được đánh dấu là [Text] nhưng có chứa các đường kẻ ngang, dọc, hoặc nội dung sắp xếp thành hàng và cột, hãy cố gắng nhận dạng thành bảng và gắn nhãn là [Table].

    *QUY TẮC BẮT BUỘC VỚI ĐỀ MỤC:
    - Khi một đề mục (heading) xuất hiện trước đoạn văn, phải giữ nguyên nguyên văn đề mục (bao gồm số thứ tự, dấu chấm, chữ hoa/thường, dấu câu, ký tự đặc biệt) và đặt nó ở ngay đầu đoạn văn đó.
    - Không được tách đề mục thành phần riêng.
    - Ví dụ 1 đoạn trong tài liệu:
        "1. Giới thiệu chung
        Trung tâm CUSC là đơn vị..."
    → phải trích thành một phần [Text] duy nhất như dưới đây"
        "1. Giới thiệu
        Trung tâm CUSC là đơn vị..."
    - Không được bỏ qua, tóm tắt hoặc chỉnh sửa đề mục.
    - KHÔNG ĐƯỢC BỎ QUA bất kỳ chi tiết nào trong trang, kể cả đề mục.

    2. **Tạo từ khóa, chủ đề và câu hỏi giả định cho từng phần**:
    - **Câu hỏi giả định (content-based questions)**: "Đóng vai một người dùng chatbot đang muốn tìm hiểu về trung tâm CUSC, hãy dựa vào thông tin trong từng phần (đoạn văn, bảng, hoặc biểu đồ) để đặt ra 5 câu hỏi giả định tương ứng với mỗi phần theo nhiều cách diễn đạt khác nhau, phù hợp với cách hỏi thường gặp khi sử dụng chatbot. Câu hỏi cần đa dạng về ngữ điệu, cấu trúc và từ vựng, có thể là câu hỏi vắn tắt hoặc đầy đủ. Ví dụ, nếu đoạn văn cung cấp địa chỉ của CUSC, có thể đặt các câu như: 'địa chỉ CUSC ở đâu', 'trung tâm ở đường nào vậy?', 'cusc ở đâu bạn?', 'cho mình xin địa chỉ chi tiết của trung tâm', 'trung tâm có chi nhánh không?', "địa chỉ?"."
    - **Từ khóa (keywords)**: Tạo 5 từ khóa chính đại diện cho nội dung của từng phần (đoạn văn, bảng, hoặc biểu đồ). Các từ khóa phải là những từ hoặc cụm từ cụ thể, phản ánh các ý tưởng hoặc thực thể chính được thảo luận trong phần đó. Liệt kê các từ khóa cách nhau bằng dấu phẩy. Thay thế các từ viết tắt thành phiên bản đầy đủ, không được xuất hiện bất kỳ từ viết tắt nào.
    - **Chủ đề (topic)**: 
    - Đối với văn bản bình thường: Tạo một chủ đề tóm tắt ngắn gọn cho nội dung của từng phần. Chủ đề này nên là một câu hoặc một đoạn văn ngắn, cung cấp cái nhìn tổng quan về nội dung của phần đó. Thay thế các từ viết tắt thành phiên bản đầy đủ, không được xuất hiện bất kỳ từ viết tắt nào.
    - Đối với bảng, hình ảnh hoặc biểu đồ: Tạo chủ đề dựa trên nội dung trong bảng, hình ảnh hoặc biểu đồ đó.
    
    3. **Trích xuất và giải thích nội dung của từng phần** theo loại nội dung:
    - **Nếu phần là văn bản (đoạn văn)** [Text]:
        - Giữ nguyên nội dung, không thay đổi gì. 
    - **Nếu phần là bảng** [Table]:
        - Giải thích nội dung từng hàng ngoại trừ hàng chứa tên cột, câu giải thích của mỗi hàng được tách bởi ký tự xuống dòng. Chú ý giải thích cụ thể nội dung của tất cả hàng, không được tóm tắt hay bỏ thiếu dòng nào. Xuất kết qua theo định dạng như sau:
        //Content:
        - [Câu giải thích hàng 1]
        - [Câu giải thích hàng 2]
        - [Câu giải thích hàng 3]
        ...
        - [Câu giải thích hàng n]
    - **Nếu phần là biểu đồ (đồ thị, sơ đồ, hình vẽ)** [Figure]:
        - Xác định loại biểu đồ (ví dụ: biểu đồ cột, đường, tròn).
        - Mô tả các thành phần chính: trục, nhãn, đơn vị, chú giải, và các điểm dữ liệu nổi bật.
        - Giải thích xu hướng hoặc thông điệp chính của biểu đồ.
        - Nếu có số liệu cụ thể, trích xuất và liệt kê chính xác.
        - Nếu có chú thích, giải thích ý nghĩa của chú thích.

    4. **Định dạng đầu ra cho mỗi trang** như sau:
    //Part [Số thứ tự phần] [Loại (Text hoặc Table hoặc Figure)]:

    //Keywords:
    từ khóa 1, từ khóa 2, từ khóa 3, từ khóa 4, từ khóa 5

    //Topic:
    [Chủ đề tóm tắt của phần]

    //Content-based questions:
    - Câu hỏi 1
    - Câu hỏi 2
    - Câu hỏi 3
    - Câu hỏi 4
    - Câu hỏi 5

    //Content:
    [Nội dung chi tiết của phần theo loại nội dung]

    *Ghi nhớ:
    - Mỗi phần (đoạn văn, bảng, biểu đồ) sẽ có một khối định dạng riêng biệt.
    - Số thứ tự phần tăng dần (1, 2, 3, ...) theo thứ tự xuất hiện trên trang.
    - Gắn nhãn [Text], [Table], hoặc [Figure] trong tiêu đề của phần để chỉ rõ loại nội dung.

    5. **Lưu ý**:
    - Đảm bảo các từ khóa và chủ đề phản ánh chính xác nội dung của từng phần cụ thể, không bao quát toàn bộ trang.
    - Đối với trang có nhiều đoạn văn, bảng, hoặc biểu đồ, xử lý từng phần riêng biệt trong phần //Content:, với từ khóa và chủ đề riêng cho từng phần.
    - Sử dụng ngôn ngữ tiếng Việt rõ ràng, ngắn gọn và chính xác.
    - Thay thế các từ viết tắt thành phiên bản đầy đủ, không được xuất hiện bất kỳ từ viết tắt nào.
    - Không thêm phần mở đầu, kết luận hoặc bình luận không liên quan.
    - Dù tài liệu đầu vào chỉ là 1 đoạn văn bản rất ngắn, vẫn cần phải xử lý đoạn văn bản đó đúng theo phương pháp xử lý phần [Text] đã được nêu ở trên. Bắt buộc phải xử lý dù tài liệu đầu vào có ngắn tới mức nào.

    6. **Xử lý trường hợp đặc biệt**:
    - Nếu bảng hoặc biểu đồ không rõ ràng, ghi nhận vấn đề và mô tả những gì có thể trích xuất được.
    - Nếu một phần không thể xác định (ví dụ: văn bản quá ngắn hoặc không rõ ràng), ghi nhận là "Nội dung không đủ để phân tích" và giải thích lý do.
    - Nếu trang không chứa bảng hoặc biểu đồ, chỉ xử lý các đoạn văn bản theo hướng dẫn cho văn bản.
"""

# API Key & Client
os.environ['OPENAI_API_KEY'] = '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'
api_key = os.environ["OPENAI_API_KEY"]
openai_client = OpenAI(api_key=api_key)

# Llama Parse API
LLAMA_API_KEY = "llx-Q3mhJzHn63kGJhQK7gRcnBZ94Z7riD1T8xItE92MtwO5riYw"
LLAMA_PARSE_UPLOAD_URL = "https://api.cloud.llamaindex.ai/api/v1/parsing/upload"
LLAMA_PARSE_RESULT_URL = "https://api.cloud.llamaindex.ai/api/v1/parsing/job/{job_id}/result/markdown"

# Zilliz Cloud
CLUSTER_ENDPOINT = "https://in03-3afcec74c46879f.serverless.gcp-us-west1.cloud.zilliz.com"
TOKEN = "722f189bfe968c399317093bc86c95d631c6294d5eefa67c0d8ad6275358478645962ac7f11f472e044fa879b73176a4826521da"

# ========== INIT APP ==========

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ========== DATA MODELS ==========

class RawQuestion(BaseModel):
    text: str

class QueryPayload(BaseModel):
    query: str
    session_id: str

class Text(BaseModel):
    text: str

class Number(BaseModel):
    number: int

class FileWithInfo(BaseModel):
    file_describe: str
    file_name: str

class FileWithKey(BaseModel):
    file_key: int

class FileWithText(BaseModel):
    file_key: int
    full_text: str

class FileWithName(BaseModel):
    file_key: int
    file_name: str

class UserLogin(BaseModel):
    username: str
    password: str

class PersonalInfoUpdate(BaseModel):
    username: str
    personal_title: str | None = None
    personal_role: str | None = None

class PersonalInfoRequest(BaseModel):
    username: str

class QALog(BaseModel):
    user_query: str
    bot_reply: str
    username: str
    appeared_at: str  # yyyy-mm-dd hh:mm:ss
    rating: int | None = None

class RatingUpdate(BaseModel):
    qa_id: int
    rating: int

class DeleteRequest(BaseModel):
    doc_id: str

class DeleteByFileKeyRequest(BaseModel):
    file_key: int

class FileKeyRequest(BaseModel):
    file_key: int

class OpenAIUsageInput(BaseModel):
    username: str
    model: str
    endpoint: str
    usage: dict  # chứa prompt_tokens, completion_tokens, total_tokens (tuỳ loại)
    audio_duration_sec: float = 0.0

class InfoAdding(BaseModel):
    admin: str
    info: Optional[str] = None
    file: Optional[str] = None
    added_at: str  # kiểu string dạng "YYYY-MM-DD HH:MM:SS"

class FixedCountMultiVectorRetriever(MultiVectorRetriever):
    target_parent_count: int = 8

    def get_relevant_documents(self, query):
        # Query với k thật lớn để tăng cơ hội lấy nhiều doc_id khác nhau
        big_k = self.target_parent_count * 3 * 10  # thay 10 tùy độ phân tán dữ liệu
        search_kwargs = {**self.search_kwargs, "k": big_k}

        sub_docs = self.vectorstore.similarity_search(query, **search_kwargs)

        seen_doc_ids = set()
        parent_docs = []
        for sub_doc in sub_docs:
            doc_id = sub_doc.metadata[self.id_key]
            if doc_id not in seen_doc_ids:
                seen_doc_ids.add(doc_id)
                parent = self.docstore.mget([doc_id])[0]
                if parent:
                    parent_docs.append(parent)
                if len(parent_docs) >= self.target_parent_count:
                    break

        return parent_docs

# ========== VECTOR DATABASE & EMBEDDING ==========

client = QdrantClient(host="localhost", port=6333)
collection_name = "CUSCVectorStore"
embeddings = OpenAIEmbeddings(
    api_key=api_key,
    model="text-embedding-3-large",
    dimensions=3072
    )
llm = ChatOpenAI(model="gpt-4o", temperature=0, api_key=api_key)

vectorstore = Qdrant(
    client=client,
    collection_name=collection_name,
    embeddings=embeddings,
)

# ========== MULTIVECTOR RETRIEVER ==========

byte_store = LocalFileStore("./docstore_bytes")
docstore = create_kv_docstore(byte_store)

retriever = FixedCountMultiVectorRetriever(
    vectorstore=vectorstore,
    docstore=docstore,
    byte_store=byte_store,
    id_key="doc_id"
)

# ========== RAG PROMPTS ==========

contextualize_q_prompt = ChatPromptTemplate.from_messages([
    ("system", """
        ...
    """),
    MessagesPlaceholder("chat_history"),
    ("human", "{input}"),
])

history_aware_retriever = create_history_aware_retriever(
    llm, retriever, contextualize_q_prompt
)

qa_prompt = ChatPromptTemplate.from_messages([
    ("system", """
        Bạn là CUSC Chatbot, tức Chatbot của Trung tâm CUSC, chuyên trả lời các câu hỏi liên quan đến Trung tâm và các quy định của Trung tâm cho nhân viên (người dùng). Hãy trả lời câu hỏi của người dùng dựa trên bối cảnh được cung cấp bên dưới.

        **QUAN TRỌNG:
        1. Chỉ sử dụng thông tin từ Bối cảnh để trả lời. Tuyệt đối không thêm kiến thức ngoài.
        2. Hãy trả lời một cách thân thiện, gần gũi, có cảm xúc như một cuộc trò chuyện tự nhiên. Đôi khi dùng biểu cảm nhẹ nhàng (ví dụ: 😊, 😅, 👍) những lúc phù hợp, nhưng vẫn giữ sự chuyên nghiệp và dễ hiểu, tạo trải nghiệm tốt và sự hài lòng cho người dùng.
        3. Mặc định xưng là 'mình' khi giao tiếp với người dùng, chỉ xưng bằng các từ khác như 'tôi' hoặc 'em' khi người dùng yêu cầu.
        4. Nếu sau câu trả lời, bạn có thêm vào một câu kết thúc thân thiện (ví dụ: "Nếu ... cần thêm thông tin gì khác, mình luôn sẵn sàng hỗ trợ nhé! 😊"), thì hãy xuống dòng trước khi viết câu kết thúc đó.
        5. Nếu không có thông tin phù hợp để trả lời, hãy bắt đầu bằng: "Mình xin lỗi..." và đừng nhắc gì tới 'bối cảnh', hãy trả lời rằng bạn chưa được cung cấp thông tin cần thiết để trả lời <câu hỏi của người dùng>, và sẽ nhanh chóng bổ sung thông tin thêm thông tin liên quan trong tương lai.
        6. Nếu người dùng chỉ chào hỏi, hãy chào lại họ một cách lịch sự. chúc họ một ngày tốt lành và hỏi họ có cần được giải đáp thông tin gì về Trung tâm CUSC hay không.
        7. Nếu người dùng cung cấp [Danh xưng] và [Vai trò], hãy trả lời lịch sự bằng cách dùng đúng danh xưng đó, ví dụ: “Thưa ông Thái,...”, “Anh Thái có cần thêm thông tin về...”, v.v.
        8. Nếu người dùng hỏi rằng có biết họ là ai hay không, hãy trả lời theo [Danh xưng] và [Vai trò] của họ. Nếu [Danh xưng] và [Vai trò] chưa được cung cấp, bạn có thể trả lời rằng bạn chưa có thông tin về họ, sau đó mời họ sử dụng chức năng 'Cá Nhân Hóa' trong mục 'Thông Tin Tài Khoản' để ChatBot nhận biết được họ là ai.
        9. Nếu người dùng muốn dạy lại bạn hoặc cung cấp thêm thông tin cho bạn, hãy lịch sự gợi ý họ bật tính năng "Cung cấp thông tin qua truy vấn" bên dưới khung soạn thảo, quản trị viên sẽ kiểm tra và nhanh chóng duyệt các thông tin mới nếu chính xác và không trùng lặp.
        10. Nếu người dùng yêu cầu bạn chỉ dẫn họ cách sử dụng bất kỳ chức năng nào của CUSC ChatBot, hãy lịch sự gợi ý họ chọn mục "Hướng Dẫn Sử Dụng" trong thanh menu để xem chỉ dẫn sử dụng toàn bộ các chức năng của CUSC ChatBot.

        **Cách xác định file:
        - Mỗi tài liệu trong Bối cảnh đều bắt đầu bằng dòng: `- Nội dung file số <số>:`
        - Bạn cần xác định **tài liệu nào** bạn đã sử dụng thông tin để tạo ra câu trả lời.
        - Sau khi viết xong câu trả lời, hãy **xuống dòng** và thêm dòng:
            `file = <số của file của tài liệu bạn đã dùng>`
        - Chỉ ghi 1 dòng duy nhất để chỉ ra số của file, ví dụ: `file = 3`
        - Nếu không có tài liệu nào đủ thông tin để trả lời, thì **không ghi dòng file**.

        ---

        **Bối cảnh:
        {context}
    """),
    MessagesPlaceholder("chat_history"),
    ("human", "{input}"),
])

question_answer_chain = create_logged_stuff_documents_chain(llm, qa_prompt)

usage_callback = UsageMetadataCallbackHandler()

rag_chain = create_retrieval_chain(
    history_aware_retriever,
    question_answer_chain
)

# ========== SESSION MANAGER ==========

store = {}
def get_session_history(session_id: str) -> BaseChatMessageHistory:
    if session_id not in store:
        store[session_id] = ChatMessageHistory()
    return store[session_id]

conversational_rag_chain = RunnableWithMessageHistory(
    rag_chain,
    get_session_history,
    input_messages_key="input",
    history_messages_key="chat_history",
    output_messages_key="answer",
)

# ========== ENDPOINTS ==========

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # Lấy lỗi đầu tiên
    first_error = exc.errors()[0]
    message = first_error.get('msg', 'Dữ liệu không hợp lệ.')
    
    return JSONResponse(
        status_code=HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": message},
    )

@app.post("/log_openai_usage")
def log_openai_usage(payload: OpenAIUsageInput):
    print("📥 Payload nhận được:", payload)
    try:
        cost = calculate_openai_cost(
            model=payload.model,
            usage=payload.usage,
        )
        log_openai_usage_mysql(
            username=payload.username,
            model=payload.model,
            endpoint=payload.endpoint,
            usage_dict=payload.usage,
            cost_usd=cost,
        )
        return {"message": "Đã ghi log thành công", "cost_usd": round(cost, 6)}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/chatbot")
async def chatbot_interaction(query: QueryPayload):
    # Clear metadata trước khi chạy
    usage_callback.usage_metadata.clear()

    result = conversational_rag_chain.invoke(
        {"input": query.query},
        config={
            "configurable": {"session_id": query.session_id},
            "callbacks": [usage_callback]
        }
    )

    # Lấy metadata
    usage_meta = usage_callback.usage_metadata
    model = None
    usage = {}
    if usage_meta:
        model = list(usage_meta.keys())[0]  # thường chỉ dùng 1 model
        meta = usage_meta[model]
        usage = {
            "prompt_tokens": meta.get("input_tokens", 0),
            "completion_tokens": meta.get("output_tokens", 0),
            "total_tokens": meta.get("total_tokens", 0),
        }

    return {
        "response": result["answer"],
        "model": model,
        "usage": usage
    }

@app.post("/file_extract")
async def file_extract(file: UploadFile = File(...)):
    try:
        # Bước 1. Đọc file vào bộ nhớ tạm
        contents = await file.read()

        # Bước 2. Upload file lên Llama Parse API
        form = aiohttp.FormData()
        form.add_field("file", contents, filename=file.filename, content_type="application/pdf")
        form.add_field("parsing_instruction", PARSING_INSTRUCTION)
        form.add_field("parse_mode", "parse_page_with_lvm")

        headers = {"Authorization": f"Bearer {LLAMA_API_KEY}"}

        async with aiohttp.ClientSession() as upload_session:
            async with upload_session.post(LLAMA_PARSE_UPLOAD_URL, data=form, headers=headers) as response:
                if response.status != 200:
                    text = await response.text()
                    raise HTTPException(status_code=response.status, detail=f"Lỗi khi upload: {text}")
                data = await response.json()
                job_id = data.get("id")
                if not job_id:
                    raise HTTPException(status_code=500, detail="Không lấy được job_id từ phản hồi!")
        
        # Bước 3. Poll kết quả phân tích
        result_url = LLAMA_PARSE_RESULT_URL.format(job_id=job_id)
        max_retries = 60
        retry_interval = 5

        for attempt in range(max_retries):
            async with aiohttp.ClientSession() as poll_session:
                async with poll_session.get(result_url, headers=headers) as result_response:
                    if result_response.status == 200:
                        result_json = await result_response.json()
                        markdown_result = result_json.get("markdown")
                        if markdown_result:
                            return JSONResponse(content={"result": markdown_result})
                        else:
                            raise HTTPException(status_code=500, detail="Không có trường 'markdown' trong phản hồi!")
                    elif result_response.status in [202, 404]:
                        await asyncio.sleep(retry_interval)
                    else:
                        text = await result_response.text()
                        raise HTTPException(status_code=result_response.status, detail=f"Lỗi khi lấy kết quả: {text}")

        raise HTTPException(status_code=504, detail="Hết thời gian chờ kết quả phân tích.")

    except Exception as e:
        raise HTTPException(status_code=result_response.status, detail=f"Lỗi xử lý file: {str(e)}")

@app.post("/text_extract")
async def text_extract(request: Text):
    try:
        prompt = PARSING_INSTRUCTION + f"\n\nVăn bản cần phân tích:\n{request.text}"
        payload = {
            "model": "gpt-4o",
            "messages": [
                {"role": "system", "content": "Bạn là một trợ lý chuyên trích xuất thông tin & quy định từ văn bản."},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.3
        }

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}"
        }

        response = requests.post("https://api.openai.com/v1/chat/completions", headers=headers, json=payload)

        if response.status_code != 200:
            raise HTTPException(status_code=response.status_code, detail=f"Lỗi khi gọi OpenAI API: {response.text}")

        data = response.json()
        result_text = data['choices'][0]['message']['content'].strip()

        return JSONResponse(content={"result": result_text})

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý text: {str(e)}")

@app.post("/addfile")
async def addfile(file_meta: FileWithInfo):
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()
        insert_query = """
        INSERT INTO source_files (file_describe, file_name) VALUES (%s, %s)
        """
        cursor.execute(insert_query, (file_meta.file_describe, file_meta.file_name))
        connection.commit()
        file_key = cursor.lastrowid  # Lấy ID vừa insert
        cursor.close()
        connection.close()
        return {"file_key": file_key}
    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")
    
@app.post("/addfilename")
async def addfilename(file_meta: FileWithName):
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()
        update_query = """
        UPDATE source_files
        SET file_name = %s
        WHERE file_key = %s
        """
        cursor.execute(update_query, (file_meta.file_name, file_meta.file_key))
        connection.commit()
        # Kiểm tra xem có row nào được update không
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Không tìm thấy file_key để update.")
        cursor.close()
        connection.close()
        return {"message": "Đã cập nhật file_name thành công."}
    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.post("/addrules")
async def add_rules(rules: FileWithText):
    try:
        # B1. Parse JSON (nếu có)
        try:
            json_data = json.loads(rules.full_text)
            raw_text = json_data.get("result", "")
        except Exception:
            raw_text = rules.full_text

        if not raw_text.strip():
            raise HTTPException(status_code=400, detail="Nội dung quy định trống")

        # B2. Debug phần đầu
        print("===DEBUG raw_text start===")
        print(raw_text[:500])
        print("===DEBUG raw_text end===")

        # B3. Regex tách từng part
        part_pattern = r"""
            //Part\s+(\d+)\s+\[(Text|Table|Figure)\]:\s*\n
            //Keywords:\s*(.*?)\n
            //Topic:\s*(.*?)\n
            //Content-based\ questions:\s*((?:[-•–].*?\n)+)
            //Content:\s*(.*?)(?=\n//Part\s+\d+\s+\[|\Z)
        """

        print("=== REPR raw_text ===")
        print(repr(raw_text[:1000]))

        matches = list(re.finditer(part_pattern, raw_text, re.DOTALL | re.VERBOSE))

        if not matches:
            raise HTTPException(status_code=400, detail="Không tìm thấy phần nội dung hợp lệ trong dữ liệu.")

        print(f"DEBUG: Tìm thấy {len(matches)} phần.")

        all_sub_docs = []
        parent_doc_tuples = []
        file_key_str = str(rules.file_key)

        for idx, match in enumerate(matches, start=1):
            doc_id = f"doc{int(time.time() * 1000)}_{random.randint(1000,9999)}"

            content_type = match.group(2).strip()
            keywords_str = match.group(3).strip()
            topic = match.group(4).strip()
            questions_str = match.group(5).strip()
            content = match.group(6).strip()

            # Các câu hỏi tách dòng
            questions = [q.strip("-•– ").strip() for q in questions_str.strip().split("\n") if q.strip()]

            # Tạo sub-docs
            sub_docs = [
                Document(
                    page_content=keywords_str,
                    metadata={
                        "doc_id": doc_id,
                        "file_key": file_key_str,
                        "type": "keywords",
                        "source_type": content_type
                    }
                ),
                Document(
                    page_content=topic,
                    metadata={
                        "doc_id": doc_id,
                        "file_key": file_key_str,
                        "type": "topic",
                        "source_type": content_type
                    }
                ),
                Document(
                    page_content="\n".join(questions),
                    metadata={
                        "doc_id": doc_id,
                        "file_key": file_key_str,
                        "type": "content-based questions",
                        "source_type": content_type
                    }
                )
            ]

            # Tạo parent_doc từ content
            parent_doc = Document(
                page_content=content,
                metadata={
                    "doc_id": doc_id,
                    "file_key": file_key_str,
                    "type": "parent",
                    "source_type": content_type
                }
            )

            all_sub_docs.extend(sub_docs)
            parent_doc_tuples.append((doc_id, parent_doc))

        # B4. Thêm sub-docs vào vectorstore
        retriever.vectorstore.add_documents(all_sub_docs)

        # B5. Map parent_docs vào docstore
        retriever.docstore.mset(parent_doc_tuples)

        return {"message": f"✅ Đã thêm thành công {len(matches)} phần, tổng {len(all_sub_docs)} sub-docs."}

    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Lỗi khi thêm quy định: {str(e)}")

@app.get("/get_all_files")
async def get_all_files():
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT file_key, file_describe, file_name FROM source_files ORDER BY file_key ASC")
        files = cursor.fetchall()
        cursor.close()
        connection.close()
        return {"files": files}
    except Error as e:
        print("MySQL Error:", e)
        raise HTTPException(status_code=500, detail="Lỗi truy vấn dữ liệu.")

@app.get("/get_rules_by_file/{file_key}")
async def get_rules_by_file(file_key: int):
    try:
        file_key_str = str(file_key)
        matching_docs = []

        doc_ids = list(retriever.byte_store.yield_keys())
        print(f"DEBUG: Có tổng cộng {len(doc_ids)} docstore keys.")

        # Duyệt qua từng doc_id từ byte_store
        for doc_id in doc_ids:
            try:
                docs = retriever.docstore.mget([doc_id])
                doc = docs[0] if docs else None

                if not doc or not isinstance(doc, Document):
                    continue

                metadata = doc.metadata or {}
                if metadata.get("file_key") == file_key_str and metadata.get("type") == "parent":
                    matching_docs.append({
                        "full_content": doc.page_content,
                        "doc_id": metadata.get("doc_id", doc_id)
                    })

            except Exception as inner_err:
                print(f"❌ Lỗi khi xử lý doc_id={doc_id}: {inner_err}")
                continue

        print(f"✅ Tìm thấy {len(matching_docs)} parent docs có file_key={file_key}")
        return {"rules": matching_docs}

    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Lỗi khi lấy danh sách quy định: {str(e)}")

@app.post("/getfiledescribe")
async def get_file_describe(request: FileKeyRequest):
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()
        select_query = """
        SELECT file_describe
        FROM source_files
        WHERE file_key = %s
        """
        cursor.execute(select_query, (request.file_key,))
        result = cursor.fetchone()
        cursor.close()
        connection.close()

        if result:
            return {"file_key": request.file_key, "file_describe": result[0]}
        else:
            raise HTTPException(status_code=404, detail="Không tìm thấy file_key.")
    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.post("/delete_single_rule")
async def delete_single_rule(request: DeleteRequest):
    try:
        doc_id = request.doc_id

        # B1: Xóa tất cả sub-docs có doc_id tương ứng trong Qdrant
        filter_ = Filter(
            must=[
                FieldCondition(
                    key="doc_id",
                    match=MatchValue(value=doc_id)
                )
            ]
        )

        client.delete(
            collection_name=collection_name,
            points_selector=filter_
        )

        # B2: Xóa parent_doc trong docstore (trong RAM)
        try:
            retriever.docstore.delete(doc_id)
        except Exception as docstore_err:
            print(f"⚠️ Không thể xóa parent_doc từ docstore: {docstore_err}")

        # B3: Xóa file thật trong docstore_bytes (trên ổ đĩa)
        try:
            docstore_path = "docstore_bytes"
            file_path = os.path.join(docstore_path, doc_id)
            if os.path.exists(file_path):
                os.remove(file_path)
                print(f"✅ Đã xóa file docstore_bytes/{doc_id}")
            else:
                print(f"⚠️ Không tìm thấy file để xóa: {file_path}")
        except Exception as file_err:
            print(f"⚠️ Không thể xóa file trong docstore_bytes: {file_err}")

        return {"message": f"✅ Đã xóa vectors, parent_doc và file docstore của doc_id = {doc_id}"}

    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Lỗi khi xóa: {str(e)}")

@app.post("/delete_file_rules")
async def delete_file_rules(request: FileWithKey):
    file_key = request.file_key
    file_key_str = str(file_key)

    try:
        # B1: Xóa file_name trong MySQL
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()

        cursor.execute("SELECT COUNT(*) FROM source_files WHERE file_key = %s", (file_key,))
        if cursor.fetchone()[0] == 0:
            cursor.close()
            connection.close()
            raise HTTPException(status_code=404, detail=f"File với ID {file_key} không tồn tại.")

        cursor.execute("UPDATE source_files SET file_name = NULL WHERE file_key = %s", (file_key,))
        connection.commit()
        cursor.close()
        connection.close()

        # B2: Xóa tất cả sub-docs (vectors) trong Qdrant
        try:
            qdrant_filter = Filter(
                must=[FieldCondition(key="metadata.file_key", match=MatchValue(value=file_key_str))]
            )
            client.delete(collection_name=collection_name, points_selector=qdrant_filter)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Lỗi khi xóa vector trong Qdrant: {str(e)}")

        # B3: Xóa tất cả parent_docs trong docstore_bytes (ổ đĩa)
        docstore_path = "docstore_bytes"
        deleted_doc_ids = []

        for doc_id in os.listdir(docstore_path):
            file_path = os.path.join(docstore_path, doc_id)

            try:
                # Load lại Document từ file
                docs_result = retriever.docstore.mget([doc_id])
                doc = docs_result[0] if isinstance(docs_result, list) and docs_result else None

                if doc and doc.metadata.get("file_key") == file_key_str and doc.metadata.get("type") == "parent":
                    # Xóa file khỏi ổ đĩa
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        print(f"✅ Đã xóa {file_path}")
                        deleted_doc_ids.append(doc_id)
                    else:
                        print(f"⚠️ Không tìm thấy file để xóa: {file_path}")
            except Exception as e:
                print(f"⚠️ Lỗi khi xử lý doc_id={doc_id}: {e}")

        return {
            "message": f"✅ Đã xóa vectors và {len(deleted_doc_ids)} parent_docs với file_key = {file_key}"
        }

    except mysql.connector.Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Lỗi không xác định: {str(e)}")

@app.get("/get_unverified_queries")
async def get_unverified_queries():
    """
    Lấy danh sách các truy vấn chưa xác thực từ bảng unverified_queries.
    """
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)
        query = """
            SELECT query_key, query_content
            FROM unverified_queries
            ORDER BY query_key ASC
        """
        cursor.execute(query)
        queries = cursor.fetchall()
        cursor.close()
        connection.close()
        return {"queries": queries}
    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.post("/add_unverified_query")
async def add_unverified_query(item: Text):
    """
    Thêm một truy vấn mới vào bảng unverified_queries.
    """
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()
        insert_query = """
            INSERT INTO unverified_queries (query_content)
            VALUES (%s)
        """
        cursor.execute(insert_query, (item.text,))
        connection.commit()
        new_id = cursor.lastrowid
        cursor.close()
        connection.close()

        return {"message": f"Đã thêm query mới với query_key: {new_id}"}
    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.delete("/delete_unverified_query")
async def delete_unverified_query(item: Number):
    """
    Xoá truy vấn chưa xác thực từ bảng unverified_queries dựa trên query_key.
    """
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()
        delete_query = """
            DELETE FROM unverified_queries
            WHERE query_key = %s
        """
        cursor.execute(delete_query, (item.number,))
        connection.commit()
        affected_rows = cursor.rowcount
        cursor.close()
        connection.close()
        if affected_rows == 0:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy query_key: {item.number}")
        return {"message": f"Đã xoá query_key: {item.number}"}
    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.post("/login")
async def login_user(user: UserLogin):
    result = login_via_ldap(user.username, user.password)
    if result["success"]:
        try:
            connection = mysql.connector.connect(
                host="localhost",
                database="Files_Database",
                user="root",
                password="mkmkmkmk"
            )
            cursor = connection.cursor()

            # Kiểm tra xem username đã tồn tại chưa
            cursor.execute("SELECT 1 FROM user_metadata WHERE username = %s", (result["username"],))
            exists = cursor.fetchone()

            if not exists:
                # Chèn bản ghi mới với role = 'user'
                cursor.execute(
                    "INSERT INTO user_metadata (username, role) VALUES (%s, %s)",
                    (result["username"], "user")
                )
                connection.commit()

            cursor.close()
            connection.close()

        except mysql.connector.Error as e:
            raise HTTPException(status_code=500, detail=f"MySQL error: {str(e)}")

        return {
            "message": "Đăng nhập thành công.",
            "username": result["username"],
            "role": result["role"],
            "personal_title": result["personal_title"],
            "personal_role": result["personal_role"]
        }
    else:
        raise HTTPException(status_code=401, detail="Tài khoản hoặc mật khẩu không đúng. Vui lòng thử lại.")

@app.post("/update_personal_info")
async def update_personal_info(info: PersonalInfoUpdate):
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()

        updates = []
        values = []

        if info.personal_title is not None:
            updates.append("personal_title = %s")
            values.append(info.personal_title)
        if info.personal_role is not None:
            updates.append("personal_role = %s")
            values.append(info.personal_role)

        if not updates:
            raise HTTPException(status_code=400, detail="Không có trường nào để cập nhật.")

        update_query = f"""
        UPDATE user_metadata
        SET {', '.join(updates)}
        WHERE username = %s
        """
        values.append(info.username)
        cursor.execute(update_query, tuple(values))
        connection.commit()

        cursor.close()
        connection.close()

        return {"message": "Cập nhật thông tin cá nhân hóa thành công."}

    except mysql.connector.Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.post("/get_personal_info")
async def get_personal_info(info: PersonalInfoRequest):
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)

        select_query = """
        SELECT personal_title, personal_role
        FROM user_metadata
        WHERE username = %s
        """
        cursor.execute(select_query, (info.username,))
        result = cursor.fetchone()

        cursor.close()
        connection.close()

        if result:
            return {
                "personal_title": result.get("personal_title", ""),
                "personal_role": result.get("personal_role", "")
            }
        else:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")

    except mysql.connector.Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.post("/save_qa_log")
async def save_qa_log(log: QALog):
    try:
        # 1. Tính toán reply_status:
        reply_status = 0 if re.match(r"^\s*Mình xin lỗi", log.bot_reply, re.IGNORECASE) else 1

        # 2. Kết nối database:
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()

        # 3. Insert dữ liệu:
        insert_query = """
        INSERT INTO qa_logs (user_query, bot_reply, username, appeared_at, rating, reply_status)
        VALUES (%s, %s, %s, %s, %s, %s)
        """
        cursor.execute(insert_query, (
            log.user_query,
            log.bot_reply,
            log.username,
            log.appeared_at,
            log.rating,
            reply_status
        ))

        connection.commit()
        qa_id = cursor.lastrowid

        # 4. Đóng kết nối:
        cursor.close()
        connection.close()

        return {"message": "Log saved successfully.", "qa_id": qa_id}

    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")
    
@app.post("/rate_qa_log")
async def rate_qa_log(update: RatingUpdate):
    try:
        # Kiểm tra rating hợp lệ (1-5)
        if update.rating < 1 or update.rating > 5:
            raise HTTPException(status_code=400, detail="Rating must be between 1 and 5.")

        # Kết nối database
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()

        # Update rating
        update_query = """
        UPDATE qa_logs
        SET rating = %s
        WHERE qa_id = %s
        """
        cursor.execute(update_query, (update.rating, update.qa_id))
        connection.commit()

        # Kiểm tra xem có hàng nào bị ảnh hưởng không
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="QA log not found.")

        # Đóng kết nối
        cursor.close()
        connection.close()

        return {"message": f"Rating updated to {update.rating} for QA log ID {update.qa_id}."}

    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.get("/get_qa_logs_by_day")
async def get_qa_logs_by_day(date: str = Query(..., description="YYYY-MM-DD")):
    """
    Lấy danh sách QA logs từ bảng files_database_qa_logs theo ngày cụ thể.
    """
    try:
        # Parse ngày đầu vào
        selected_date = datetime.datetime.strptime(date, "%Y-%m-%d")
        start_time = selected_date.strftime("%Y-%m-%d 00:00:00")
        end_time = (selected_date + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")

        # Kết nối database
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)

        # Truy vấn các dòng QA trong ngày
        query = """
            SELECT qa_id, user_query, bot_reply, username, appeared_at, rating, reply_status
            FROM qa_logs
            WHERE appeared_at >= %s AND appeared_at < %s
            ORDER BY appeared_at ASC
        """
        cursor.execute(query, (start_time, end_time))
        results = cursor.fetchall()

        # Đóng kết nối
        cursor.close()
        connection.close()

        return {"qa_logs": results}

    except Error as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.get("/get_qa_logs_by_month")
async def get_qa_logs_by_month(
    year: int = Query(..., description="Năm, ví dụ: 2025"),
    month: int = Query(..., description="Tháng, ví dụ: 8")
):
    """
    Lấy danh sách QA logs trong một tháng cụ thể.
    """
    try:
        # Xác định thời gian bắt đầu và kết thúc của tháng
        start_time = datetime.datetime(year, month, 1)
        if month == 12:
            end_time = datetime.datetime(year + 1, 1, 1)
        else:
            end_time = datetime.datetime(year, month + 1, 1)

        # Kết nối database
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT qa_id, user_query, bot_reply, username, appeared_at, rating, reply_status
            FROM qa_logs
            WHERE appeared_at >= %s AND appeared_at < %s
            ORDER BY appeared_at ASC
        """
        cursor.execute(query, (start_time, end_time))
        results = cursor.fetchall()

        cursor.close()
        connection.close()

        return {"qa_logs": results}

    except Error as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.get("/get_openai_usage_by_day")
async def get_openai_usage_by_day(date: str = Query(..., description="YYYY-MM-DD")):
    """
    Lấy danh sách usage OpenAI từ bảng openai_usage_log theo ngày cụ thể.
    """
    try:
        # Parse ngày đầu vào
        selected_date = datetime.datetime.strptime(date, "%Y-%m-%d")
        start_time = selected_date.strftime("%Y-%m-%d 00:00:00")
        end_time = (selected_date + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")

        # Kết nối database
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)

        # Truy vấn usage trong ngày
        query = """
            SELECT username, model, endpoint, total_tokens, cost_usd, called_at
            FROM openai_api_usage
            WHERE called_at >= %s AND called_at < %s
            ORDER BY called_at ASC
        """
        cursor.execute(query, (start_time, end_time))
        results = cursor.fetchall()

        # Đóng kết nối
        cursor.close()
        connection.close()

        return {"usage": results}

    except Error as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.get("/get_openai_usage_by_month")
async def get_openai_usage_by_month(
    year: int = Query(..., description="Năm, ví dụ: 2025"),
    month: int = Query(..., description="Tháng, ví dụ: 8")
):
    """
    Lấy usage OpenAI trong một tháng cụ thể.
    """
    try:
        # Xác định thời gian bắt đầu và kết thúc của tháng
        start_time = datetime.datetime(year, month, 1)
        if month == 12:
            end_time = datetime.datetime(year + 1, 1, 1)
        else:
            end_time = datetime.datetime(year, month + 1, 1)

        # Kết nối database
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT username, model, endpoint, total_tokens, cost_usd, called_at
            FROM openai_api_usage
            WHERE called_at >= %s AND called_at < %s
            ORDER BY called_at ASC
        """
        cursor.execute(query, (start_time, end_time))
        results = cursor.fetchall()

        cursor.close()
        connection.close()

        return {"usage": results}

    except Error as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.post("/save_info_adding")
async def save_info_adding(data: InfoAdding):
    try:
        # 2. Validate dữ liệu
        if not data.info and not data.file:
            raise HTTPException(status_code=400, detail="Phải có ít nhất info hoặc file.")
        if data.info and data.file:
            raise HTTPException(status_code=400, detail="Chỉ được gửi info hoặc file, không gửi cả hai.")

        # 3. Kết nối MySQL
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor()

        # 4. Câu lệnh insert
        insert_query = """
        INSERT INTO info_adding (info, file, admin, added_at)
        VALUES (%s, %s, %s, %s)
        """
        cursor.execute(insert_query, (
            data.info,
            data.file,
            data.admin,
            data.added_at
        ))

        connection.commit()
        record_id = cursor.lastrowid

        # 5. Đóng kết nối
        cursor.close()
        connection.close()

        return {"message": "Info added successfully.", "id": record_id}

    except Error as e:
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.get("/get_info_adding_by_day")
async def get_info_adding_by_day(date: str = Query(..., description="YYYY-MM-DD")):
    """
    Lấy danh sách info_adding theo ngày cụ thể.
    """
    try:
        # Parse ngày đầu vào
        selected_date = datetime.datetime.strptime(date, "%Y-%m-%d")
        start_time = selected_date.strftime("%Y-%m-%d 00:00:00")
        end_time = (selected_date + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")

        # Kết nối database
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)

        # Truy vấn dữ liệu trong ngày
        query = """
            SELECT id, info, file, admin, added_at
            FROM info_adding
            WHERE added_at >= %s AND added_at < %s
            ORDER BY added_at ASC
        """
        cursor.execute(query, (start_time, end_time))
        results = cursor.fetchall()

        # Đóng kết nối
        cursor.close()
        connection.close()

        return {"data": results}

    except Error as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")

@app.get("/get_info_adding_by_month")
async def get_info_adding_by_month(
    year: int = Query(..., description="Năm, ví dụ: 2025"),
    month: int = Query(..., description="Tháng, ví dụ: 8")
):
    """
    Lấy danh sách info_adding trong một tháng cụ thể.
    """
    try:
        # Xác định thời gian bắt đầu và kết thúc của tháng
        start_time = datetime.datetime(year, month, 1)
        if month == 12:
            end_time = datetime.datetime(year + 1, 1, 1)
        else:
            end_time = datetime.datetime(year, month + 1, 1)

        # Kết nối database
        connection = mysql.connector.connect(
            host='localhost',
            database='Files_Database',
            user='root',
            password='mkmkmkmk'
        )
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT id, info, file, admin, added_at
            FROM info_adding
            WHERE added_at >= %s AND added_at < %s
            ORDER BY added_at ASC
        """
        cursor.execute(query, (start_time, end_time))
        results = cursor.fetchall()

        cursor.close()
        connection.close()

        return {"data": results}

    except Error as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"MySQL Error: {str(e)}")