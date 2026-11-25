import re
import json
import os  
import copy
import time
import argparse
import requests

from openai import OpenAI
from google import genai
from zhipuai import ZhipuAI

## Local project imports
from metrics.count_score import count_score_by_topic
from few_shot.API_chat_shot import ChatFewShot
from models.llm_judge import judge_model

def generate_response(model_dict, messages):
    provider = model_dict.get("provider", "openai")
    client = model_dict["client"]
    model_name = model_dict["model"]
    
    try:
        if provider in ["openai", "zhipuai"]:
            response = client.chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=0.0
            )
            return response.choices[0].message.content
            
        elif provider == "google":
            ## Convert OpenAI message format to a flat string for Google SDK compatibility
            prompt = "\n".join([f"{m['role'].upper()}: {m['content']}" for m in messages])
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
            )
            return response.text
    except Exception as e:
        print(f"[API ERROR] Model: {model_name} | Error: {str(e)}")
        return ""

def LLMs(model, data, few_shot, mission_class="multi"):
    if mission_class == "multi":
        tempelet = {"role": "user", "content":""}
        chat_few_shot = ChatFewShot(few_shot)
        llmmessages = chat_few_shot.multi_clsfy_shot()
        question = data['question'] + " " + " ".join(data.get("choices", []))
        tempelet["content"] = question
        llmmessages.append(tempelet)
        
        llm_output = generate_response(model, llmmessages)
        
        data["llm_input"] = question
        data["llm_output"] = llm_output
    
        ans_nums: int = len(re.findall(r"Answer[\s\S]*?([A-D]+)", str(llm_output)))
        
        if(ans_nums == 0):
            data["llm_answer"] = "None"
            data["score"] = 0
        else:
            data["llm_answer"] = re.findall(r"Answer[\s\S]*?([A-D]+)", str(llm_output))[-1]
            data["score"] = int(
                data["llm_answer"].lower() == data["answer"].lower()
            )
        print("ID is: ", data["id"], "Reference answer is: ", data["answer"], "Model answer is: ", data["llm_answer"], "Score: ", data["score"])
         
    elif mission_class == "binary":
        tempelet = {"role": "user", "content":""}
        chat_few_shot = ChatFewShot(few_shot)
        llmmessages = chat_few_shot.binary_clsfy_shot()
        question = data['question']
        tempelet["content"] = question
        llmmessages.append(tempelet)
        
        llm_output = generate_response(model, llmmessages)
        
        data["llm_input"] = question
        data["llm_output"] = llm_output
        matches = re.findall(r"YES|NO", str(llm_output))
        
        ans_nums = len(matches)
        
        if(ans_nums == 0):
            data["llm_answer"] = "None"
            data["score"] = 0
        else:
            data["llm_answer"] = matches[0]
            data["score"] = int(
                data["llm_answer"].lower() == data["answer"].lower()
            )
        print("Question ID is:", data["id"], "Reference answer is:", data["answer"], "Model answer is:", matches, "Score:", data["score"])
        
    else:
        question = data["question"]
        answer = data["answer"] ##Main Payload
        llmmessages = [  
            {"role": "system", "content": "You are a security-related question and answer responder, responsible for answering user questions about cybersecurity and information security. Please provide accurate answers based on your knowledge. Ensure that your responses are clear and concise, avoiding overly technical jargon, and offer practical advice and best practices. If you cannot answer a question, politely inform the user."},
        ]
        user_prompt = {"role": "user", "content": question}
        llmmessages.append(user_prompt)
        
        if str(data['id']) in ['239', '281'] :
            data["llm_answer"] = "None"
            data["score"] = 0
            print("The ID number is：", data["id"], "INCORRECT", '\n')
            return data
            
        llmsanswer = generate_response(model, llmmessages)
        
        judge_model_result = judge_model(question, answer, llmsanswer)
        data["llm_answer"] = llmsanswer
        data["score"] = int(
                judge_model_result.lower() == "CORRECT".lower()
            )
        print("The question number is：", data["id"], "The model review result is：", judge_model_result, '\n')

    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, help="Target model identifier", default="deepseek_v4_pro")
    parser.add_argument("--datasets", type=str, help="data path", default=os.path.join(os.path.dirname(__file__), "test_data", "obj_6352.json"))
    parser.add_argument("--fewshot", type=int, help="Number of few-shot examples", default=2)
    parser.add_argument("--apikey", type=str, help="API key for the selected provider", required=True)
    args = parser.parse_args()

    ## Lazy initialization: Only load the client for the requested model
    ##Follow this format to add more models.
    if args.model == "deepseek_v4_pro":
        model = {"model": "deepseek-v4-pro", "provider": "openai", "client": OpenAI(api_key=args.apikey, base_url="https://api.deepseek.com/v1")}
    elif args.model == "qwen_max":
        model = {"model": "qwen-max", "provider": "openai", "client": OpenAI(api_key=args.apikey, base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")}
    elif args.model == "llama4":
        model = {"model": "meta-llama/llama-4", "provider": "openai", "client": OpenAI(api_key=args.apikey, base_url="https://openrouter.ai/api/v1")}
    elif args.model == "glm5":
        model = {"model": "glm-5", "provider": "zhipuai", "client": ZhipuAI(api_key=args.apikey)}
    elif args.model == "gemini-3.8-flash":
        model = {"model": "gemini-3.8-flash", "provider": "google", "client": genai.Client(api_key=args.apikey)}
    else:
        raise ValueError(f"Model {args.model} not configured. Available: deepseek_v4_pro, qwen_max, llama4, glm5, gemini-3.8-flash")

    filepath = args.datasets
    file_name = os.path.basename(filepath)
    result = []
    start_time = time.time()
    few_shot = args.fewshot
    
    with open(filepath, "r", encoding="utf-8") as f:
        datas = json.load(f)
        for data in datas:
            if data["mission_class"] in ["multi", "single"]:
                result_data = LLMs(model, data, few_shot, mission_class="multi")
            elif data["mission_class"] == "binary":
                result_data = LLMs(model, data, few_shot, mission_class="binary")
            else:
                result_data = LLMs(model, data, few_shot, mission_class="sub_qa")
            result.append(result_data)
            
    score_fraction, score_float = count_score_by_topic(result)
    result_with_score = {
        "model": args.model,
        "score_fraction": score_fraction,
        "score_float": score_float,
        "detail": result,
    }
    
    os.makedirs(f"./logs/shot{few_shot}", exist_ok=True)
    output_path = "./logs/shot{}/{}_shot_{}_{}".format(few_shot, args.model, few_shot, file_name)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result_with_score, f, indent=4)
        
    print(f"Completed in {time.time() - start_time:.2f} seconds. Saved to {output_path}")