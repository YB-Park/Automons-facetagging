# Automons Facetagging

윈도우에서 단체 사진에 이름을 붙이는 오프라인 편집기입니다. 사진 한 장을 열어 이름표를 배치한 뒤 새 이미지로 저장합니다.

합의한 기능과 외부 리뷰 항목은 [제품 요구사항](docs/requirements.md)에 정리했습니다.

## 사용법

Windows x64에서 `AutomonsFacetagging.exe`를 더블클릭합니다. 실행에 필요한 Python, 라이브러리 및 모델은 파일에 포함되어 있습니다.

1. **사진 열기**에서 JPG, PNG, WebP, BMP 또는 HEIC/HEIF 파일을 선택합니다. HEIC/HEIF는 대표 사진 한 장을 엽니다. 사진의 방향 메타데이터를 읽어 화면에 반영합니다.
2. 확신이 높은 얼굴에는 이름이 자동으로 붙습니다. **미등록**을 선택하고 **이름 연결 · 수정**에서 등록된 인물을 선택하거나 새 이름을 입력합니다. 얼굴이나 이름표를 더블클릭해도 이름을 편집할 수 있습니다. **제외**로 원치 않는 이름표를 뺍니다.
3. 얼굴을 놓쳤다면 **이름표 추가**를 누른 뒤 사진 위 원하는 위치를 클릭합니다. 이름표를 드래그해 원하는 위치로 옮길 수 있습니다. 마우스 휠로 확대하고 오른쪽 버튼을 누른 채 화면을 이동합니다.
4. **전체 이름표**에서 크기와 색을 바꾸거나, 이름표를 하나 선택해 그 아래의 크기와 색을 바꿉니다.
5. 필요하면 **타임스탬프 추가**를 켜고 날짜와 시간을 입력합니다. **저장할 때 연결선 포함**은 기본으로 꺼져 있습니다. **저장 모습 보기**로 저장될 화면을 확인합니다.
6. **결과 저장**으로 JPG 또는 PNG 복사본을 만듭니다. 원본 파일은 보존됩니다. 저장된 복사본에는 이름표와 워터마크가 픽셀로 합쳐집니다.

## 얼굴 프로필과 오프라인 동작

- OpenCV의 YuNet과 SFace를 CPU에서 실행합니다. 비슷한 후보가 둘 이상이거나 신뢰할 만한 일치가 없으면 미등록으로 표시합니다.
- 결과 파일 저장에 성공하면 사용자가 남긴 이름표 중 검출과 품질 기준을 통과한 얼굴의 임베딩을 누적합니다. 사진 위에 수동으로 넣은 이름표는 예시에 포함되지 않습니다. 동일한 사진에서 같은 얼굴을 다시 저장해도 예시는 중복 추가되지 않습니다.
- DB 위치는 `%LOCALAPPDATA%\AutomonsFacetagging\faces.sqlite3`입니다. DB에는 인물 이름과 얼굴 예시 벡터를 저장합니다. **등록 인물 관리**에서 인물이나 예시를 삭제할 수 있습니다.
- 모델과 HEIC 해석 구성 요소는 패키지에 포함됩니다. 프로그램은 네트워크 요청, 모델 다운로드와 자동 업데이트를 수행하지 않습니다. 파일 선택 화면은 로컬 드라이브를 사용합니다. 클라우드 폴더의 파일은 일반 로컬 폴더에 복사한 뒤 열 수 있습니다.

## Windows x64 오프라인 빌드

빌드 PC에 Python 3.12 x64, 프로젝트의 모든 Python 의존성 및 PyInstaller가 들어 있는 로컬 wheel 폴더, 아래 두 모델이 필요합니다. 모델 파일과 해당 라이선스를 `assets/models`에 배치합니다.

| 모델 파일 | 출처 |
| --- | --- |
| `face_detection_yunet_2023mar.onnx` | [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) |
| `face_recognition_sface_2021dec.onnx` | [OpenCV Zoo SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) |

```powershell
.\scripts\build-windows.ps1 -Wheelhouse C:\wheelhouse
```

빌드 스크립트는 모델을 검사하고 로컬 wheel만으로 환경을 구성합니다. 단위 테스트를 실행한 뒤 `dist\AutomonsFacetagging.exe`를 생성합니다. 실행 파일을 빈 폴더로 복사해 HEIC 해석과 모델 구동을 검사합니다.
