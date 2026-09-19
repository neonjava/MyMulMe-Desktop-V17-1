# Third-party packaging notice

## InsightFace 0.7.3

MyMulMe includes `wheels/insightface-0.7.3-py3-none-any.whl`, built from the official InsightFace 0.7.3 source distribution published on PyPI.

The upstream package always compiles its optional Face3D Cython/C++ extension. MyMulMe uses only `insightface.app.FaceAnalysis` and the ONNX model zoo for detection and recognition, so this bundled inference wheel omits that extension. It also removes the native `onnx` parser dependency: for the pinned `buffalo_l` models, preprocessing constants are fixed to the values selected by upstream graph inspection, while model execution remains with ONNX Runtime. Face swapping is excluded. These changes avoid Visual Studio/Windows SDK requirements and `onnx_cpp2py_export` DLL failures.

InsightFace code is distributed under the MIT License. The pretrained InsightFace models are provided for non-commercial research use; consult the upstream project before other use.

Upstream project: <https://github.com/deepinsight/insightface>

Bundled wheel SHA-256: `0c0d627b684fead3cbed037bb9b2812baf4616b8c706d559cd1788d418a15eae`

### MIT License

Copyright (c) InsightFace Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## TorchVision Mask R-CNN ResNet-50 FPN v2

MyMulMe Interactive Scene Explorer utilizes the official PyTorch TorchVision implementation of Mask R-CNN with a ResNet-50-FPN backbone (`maskrcnn_resnet50_fpn_v2`) trained on COCO train2017:
- Model Identifier: `torchvision.models.detection.maskrcnn_resnet50_fpn_v2`
- Default Weights: `MaskRCNN_ResNet50_FPN_V2_Weights.DEFAULT` (COCO_V1)
- Weights URL: `https://download.pytorch.org/models/maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth`
- Upstream: <https://github.com/pytorch/vision>
- License: BSD 3-Clause License

### BSD 3-Clause License

Copyright (c) Soumith Chintala 2016,
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

* Neither the name of the copyright holder nor the names of its
  contributors may be used to endorse or promote products derived from
  this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
