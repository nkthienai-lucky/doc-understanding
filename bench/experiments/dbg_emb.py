import sys,numpy as np,torch; sys.path.insert(0,"/home/user/exp")
from lab import *
def main():
    m=SentenceTransformer("Qwen/Qwen3-Embedding-0.6B",device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); m.max_seq_length=1024
    print("pooling/tokenizer:",m[1].get_pooling_mode_str() if hasattr(m[1],'get_pooling_mode_str') else m[1], "| padding_side:",m.tokenizer.padding_side,"| modules:",[type(x).__name__ for x in m])
    a="Thời gian thử việc tối đa là bao nhiêu ngày"
    b="Không quá 60 ngày đối với công việc có chức danh nghề nghiệp cần trình độ chuyên môn, kỹ thuật từ cao đẳng trở lên"
    c="Nghỉ hằng năm của người lao động làm việc đủ 12 tháng là 12 ngày làm việc"
    def enc(t,**k): return m.encode(t,convert_to_tensor=True,**k).float()
    solo=enc([a]); batch=enc([a,b,c])
    cos=lambda x,y: float(torch.nn.functional.cosine_similarity(x,y,dim=-1))
    print("same text solo vs in-batch cosine:",round(cos(solo[0],batch[0]),4))
    print("query vs relevant passage:",round(cos(batch[0],batch[1]),3),"| vs irrelevant:",round(cos(batch[0],batch[2]),3))
    INST="Instruct: Given a web search query, retrieve relevant passages\nQuery:"
    q=enc([INST+a])[0]; docs=enc([b,c])
    print("with instruction -> relevant",round(cos(q,docs[0]),3),"irrelevant",round(cos(q,docs[1]),3))
    q2=enc([f"Instruct: Given a Vietnamese legal question, retrieve the legal provision that answers it\nQuery:{a}"])[0]
    print("legal instruction -> relevant",round(cos(q2,docs[0]),3),"irrelevant",round(cos(q2,docs[1]),3))
    # fp32 vs bf16
    m32=SentenceTransformer("Qwen/Qwen3-Embedding-0.6B",device="cpu"); m32.max_seq_length=1024
    x=m32.encode([a,b],convert_to_tensor=True).float()
    print("bf16 vs fp32 cosine (same text):",round(cos(solo[0],x[0].unsqueeze(0)[0]),4), "| passage:",round(cos(batch[1],x[1]),4))
if __name__=="__main__": main()
