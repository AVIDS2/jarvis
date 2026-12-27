"""Specialize the pinned single-token MOSS decoder for batched text continuation.

The reference is a fixed prefix. Reusing its KV state requires a distinct position
per text token AND a causal mask within the new suffix. The stock single-frame
decode graph accepts a sequence dimension but broadcasts one position and mask.
"""
import sys
from pathlib import Path
import onnx
from onnx import TensorProto, helper

root = Path(__file__).resolve().parents[1]/"runtime/voice-lab/MOSS-TTS-Nano-100M-ONNX"
model = onnx.load(root/"moss_tts_decode_step.onnx", load_external_data=False)
graph = model.graph
graph.input.extend([
    helper.make_tensor_value_info("positions",TensorProto.FLOAT,["batch","step_seq"]),
    helper.make_tensor_value_info("blocked",TensorProto.BOOL,["batch",1,"step_seq","total_seq"]),
])
pos = masks = 0
for node in graph.node:
    if node.op_type=="Einsum" and node.name.startswith("/rotary_emb"):
        node.input[0]="positions"
        pos+=1
    if node.op_type=="Where" and node.input[2].startswith("/Mul_"):
        node.input[0]="blocked"
        masks+=1
if (pos,masks)!=(12,12):
    raise RuntimeError("Unexpected ONNX graph")
step = root/"jarvis_text_step.onnx"
verify = "--verify" in sys.argv
if verify:
    if step.read_bytes() != model.SerializeToString():
        raise RuntimeError("Outdated streaming graph. Run setup-local-voice.ps1.")
else:
    step.write_bytes(model.SerializeToString())
if "--int8" in sys.argv:
    from onnxruntime.quantization import quantize_dynamic, QuantType
    out = root.parent/"cpu-int8"
    if not verify:
        out.mkdir(exist_ok=True)
    for path in (step, root/"moss_tts_local_fixed_sampled_frame.onnx"):
        if verify:
            onnx.checker.check_model(str(out/path.name))
        else:
            staged = out/(path.stem+".new.onnx")
            quantize_dynamic(path, staged, weight_type=QuantType.QInt8, op_types_to_quantize=["MatMul"],
                             extra_options={"MatMulConstBOnly":True})
            onnx.checker.check_model(str(staged))
            staged.replace(out/path.name)
