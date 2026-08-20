from openai import OpenAI
import os

client = OpenAI(
    # 如果没有配置环境变量，请用阿里云百炼API Key替换：api_key="sk-xxx"
    api_key="sk-ws-H.EPRDDDM.yJWc.MEQCIAzmeqG39-GfzOZuGEWIvpC_V4TeoJNb4DzVpzc9H919AiB5M8ZVD0F3J95cuAI4Npbqzc4o7lN3xXZcEa_0mHaqVA",
     base_url="https://ws-xok73ezp09uo6sh5.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
)

messages = [{"role": "user", "content": "你是谁"}]
completion = client.chat.completions.create(
    model="qwen3.8-max",  # 您可以按需更换为其它深度思考模型
    messages=messages,
    extra_body={"enable_thinking": True},
    stream=True
)
is_answering = False  # 是否进入回复阶段
print("\n" + "=" * 20 + "思考过程" + "=" * 20)
for chunk in completion:
    if not chunk.choices:
        continue
    delta = chunk.choices[0].delta
    if hasattr(delta, "reasoning_content") and delta.reasoning_content is not None:
        if not is_answering:
            print(delta.reasoning_content, end="", flush=True)
    if hasattr(delta, "content") and delta.content:
        if not is_answering:
            print("\n" + "=" * 20 + "完整回复" + "=" * 20)
            is_answering = True
        print(delta.content, end="", flush=True)

# import os
# from openai import OpenAI

# client = OpenAI(
#     api_key="sk-ws-H.EPRDDDM.yJWc.MEQCIAzmeqG39-GfzOZuGEWIvpC_V4TeoJNb4DzVpzc9H919AiB5M8ZVD0F3J95cuAI4Npbqzc4o7lN3xXZcEa_0mHaqVA",
#     base_url="https://ws-xok73ezp09uo6sh5.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
# )

# completion = client.chat.completions.create(
#     model="qwen3.5-ocr",
#     messages=[
#         {
#             "role": "user",
#             "content": [
#                 {
#                     "type": "image_url",
#                     "image_url": {
#                         "url": "https://help-static-aliyun-doc.aliyuncs.com/file-manage-files/zh-CN/20241108/ctdzex/biaozhun.jpg"
#                     },
#                 },
#                 {"type": "text", "text": "请仅输出图像中的文本内容。"},
#             ],
#         },
#     ],
# )
# print(completion.choices[0].message.content)