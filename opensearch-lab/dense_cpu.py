"""Experiment C reference CPU implementation: mean pool, learned projection, L2 norm."""
import os
from pathlib import Path

LAB = Path(__file__).resolve().parent
os.environ['HF_HOME'] = str(LAB / '.cache/huggingface')
os.environ['TORCH_HOME'] = str(LAB / '.cache/torch')
os.environ['XDG_CACHE_HOME'] = str(LAB / '.cache')
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['HF_HUB_DISABLE_XET'] = '1'

MODEL = 'opensearch-project/opensearch-neural-embed-v1'
REVISION = '6bf3d28a4d19a62ef1a396c31ae9b13eccd798ba'
QUERY_PROMPT = 'Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:'


class DenseCPU:
    def __init__(self):
        import torch
        from huggingface_hub import snapshot_download
        from transformers import AutoModel, AutoTokenizer
        from safetensors.torch import load_file
        self.torch = torch
        torch.set_num_threads(4)
        self.path = snapshot_download(
            MODEL, revision=REVISION,
            allow_patterns=['model.safetensors','2_Dense/model.safetensors','*.json','merges.txt','vocab.json'],
            max_workers=1,
        )
        self.tokenizer = AutoTokenizer.from_pretrained(self.path, trust_remote_code=False)
        self.model = AutoModel.from_pretrained(self.path, trust_remote_code=False,
                                               dtype=torch.float32, low_cpu_mem_usage=True).to('cpu').eval()
        self.projection = load_file(str(Path(self.path)/'2_Dense/model.safetensors'),device='cpu')
        self.parameter_count = sum(p.numel() for p in self.model.parameters()) + sum(t.numel() for t in self.projection.values())

    def encode(self, text, query=False):
        torch = self.torch
        content = QUERY_PROMPT + text if query else text
        batch = self.tokenizer([content],padding=True,truncation=False,return_tensors='pt')
        tokens = batch['input_ids'].shape[1]
        if tokens > 8192:
            raise ValueError('Input exceeds model limit; refusing silent truncation.')
        with torch.inference_mode():
            hidden = self.model(**batch).last_hidden_state
            mask = batch['attention_mask'].unsqueeze(-1).to(hidden.dtype)
            pooled = (hidden*mask).sum(1)/mask.sum(1)
            vector = torch.nn.functional.normalize(
                pooled@self.projection['linear.weight'].T + self.projection['linear.bias'],dim=-1)[0]
        if vector.shape[0] != 2048 or not torch.isfinite(vector).all().item():
            raise RuntimeError('Invalid 2,048-dimensional output.')
        norm = torch.linalg.vector_norm(vector).item()
        if abs(norm-1)>1e-4:raise RuntimeError('Output normalization failed.')
        return vector.tolist(),tokens
