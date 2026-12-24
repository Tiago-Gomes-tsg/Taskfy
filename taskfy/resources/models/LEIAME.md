Modelos do MediaPipe, do Google, licença Apache 2.0 (https://www.apache.org/licenses/LICENSE-2.0).
Rodam neste computador pelo OpenCV. Não fazem conexão nem enviam dados.

| Arquivo | Origem em https://storage.googleapis.com/mediapipe-models/ | Uso |
| --- | --- | --- |
| `face_detector.tflite` e `face_landmarks_detector.tflite` | dentro de `face_landmarker/face_landmarker/float16/1/face_landmarker.task` | Achar o rosto e seus pontos |
| `person_segmenter.tflite` | `image_segmenter/selfie_segmenter_landscape/float16/latest/selfie_segmenter_landscape.tflite` | Separar a pessoa do fundo |

Eles localizam o rosto para encaixar os desenhos. Não identificam quem é a pessoa.
