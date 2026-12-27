# Licenças do que vai junto com o Taskfy

O código do Taskfy tem a [licença MIT](../LICENSE). O executável leva junto programas de outras pessoas, cada um com a sua licença. Os textos completos estão dentro dele, em Configurações, Seus dados, Licenças, e no arquivo `LICENCAS.txt` de cada Release.

| O que é | Licença | Origem |
| --- | --- | --- |
| Qt 6.11.1 e PySide6 | LGPL 3.0 | [código do Qt](https://download.qt.io/official_releases/qt/6.11/6.11.1/single/) e [do PySide6](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.1-src/) |
| FFmpeg 7.1.3, compilado pelo projeto Qt | LGPL 2.1 ou mais nova | [código do FFmpeg](https://ffmpeg.org/releases/ffmpeg-7.1.3.tar.xz) |
| Partes de outros projetos dentro do Qt, como o PDFium | BSD, MIT e outras, listadas pelo Qt | [lista do Qt](https://doc.qt.io/qt-6/licenses-used-in-qt.html) |
| Python | PSF | [python.org](https://www.python.org/) |
| OpenCV | Apache 2.0 | [opencv.org](https://opencv.org/) |
| NumPy, psutil, pypdf, segno, httplib2 e outras bibliotecas de Python | BSD, MIT e Apache 2.0 | [pypi.org](https://pypi.org/) |
| cryptography e OpenSSL | Apache 2.0 | [cryptography.io](https://cryptography.io/) e [openssl.org](https://www.openssl.org/) |
| certifi | MPL 2.0 | [certifi](https://github.com/certifi/python-certifi) |
| SQLite | Domínio público | [sqlite.org](https://www.sqlite.org/) |
| Mesa, o desenho 3D sem placa de vídeo | MIT | [mesa3d.org](https://www.mesa3d.org/) |
| Início do executável, do PyInstaller | GPL 2.0, com exceção que permite qualquer licença no programa | [pyinstaller.org](https://pyinstaller.org/) |
| Modelos de rosto e de fundo da câmera, do MediaPipe | Apache 2.0 | [MediaPipe](https://ai.google.dev/edge/mediapipe) |
| Mapas do globo, do Natural Earth | Domínio público | [naturalearthdata.com](https://www.naturalearthdata.com/) |
| Bibliotecas de execução do Visual C++ | Redistribuíveis da Microsoft | [microsoft.com](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist) |

## Trocar o Qt ou o FFmpeg por outra versão

A LGPL garante esse direito. O Qt, o PySide6 e o FFmpeg são usados sem nenhuma mudança, em arquivos `.dll` separados. O código do Taskfy e o arquivo que monta o executável são públicos: instale a versão que quiser no ambiente do Python e siga [Rodar pelo código](../README.md#rodar-pelo-código). Você pode mudar, estudar e depurar o programa à vontade.

## O que não vai junto

O Teclado Virtual do Qt, que só tem licença GPL, fica de fora do executável. O whisper.cpp, o Hermes, os programas da Oficina e as ferramentas da página Defesa não estão no executável: cada um é baixado do site oficial só quando você pede, com a licença dele.
