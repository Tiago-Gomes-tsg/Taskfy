"""Where the colours are in the ArtCraft programs that keep them in the .exe, and the role that replaces each one.

"?" is any colour and "=" keeps what is there. A version with other colours is left as it is.
"""

# Colours in a row, in this order.
TABLES = {
    "cadcraft": (
        """
        3b4453:sidebar 313844:sidebar 3c4452:surface 4e5a6e:surface_3 505a6d:surface_2 5c677c:surface_3
        232930:line 22282f:= 29303a:= 313945:= 562829:= 284a2e:= d7dbe0:text a3aab4:muted 878d96:muted
        cfd4db:text 4fa3f7:link f07a3a:= 3d8bfd:strong 4a8fff:= ?:= 9cc6ff:= 2f6bff:= ff3b3b:= 26c6e8:=
        2fd062:= 4cd97b:= ff5c5c:= ffb43c:= 6fa8ff:= 7fe07f:= ?:input 3d8bfd:strong 313844:input 3d8bfd:surface_3
        a3aab4:= ?:input 555f70:line 8fc1ff:link 2f5ea8:surface_3 2b313b:surface 3a4250:surface_2 ffd080:warn
        e8e8e8:= ffffff:=
        """,
        """
        e4e7eb:sidebar d5d9df:sidebar eef0f3:surface c8d3e2:surface_3 dce0e6:surface_2 cbd2dc:surface_3
        b3bac4:line
        """,
        """
        1d232b:text 47505c:muted 626a76:muted 343c48:text 1b6fd6:link d35a1c:= 2f7cf6:strong ?:=
        """,
        """
        2f7cf6:strong ffffff:input b6d3fb:surface_3 ?:=
        """,
        """
        a9b0ba:line 1559c0:link cfe0fa:surface_3 fbfcfd:surface e3e8ef:surface_2 8a5300:warn
        """,
    ),
    "craft-anything": (
        """
        101014:sidebar 121316:bg 1b1c1f:surface 343436:line 222325:surface_2 222326:input 6c6c6c:edge
        2a2b2e:surface_2 333437:surface_3 f2f1ee:text b3b3b2:muted 8d8d8d:faint a8a8a6:muted 1659c4:strong
        2d81ff:strong 74aaff:link ?:= ffffff:on_accent 242527:line ?:= ff6259:bad e0a23a:warn 5bbf8f:good
        060607:input
        """,
    ),
    "deckcraft": (
        """
        f5f5f5:sidebar ffffff:surface e3e3e3:line ebebeb:input
        """,
        """
        f0f0f0:bg 242424:text 5c5c5c:muted 999999:muted
        """,
        """
        d6d6d6:line e1e1e1:line ebebeb:surface_3 dedede:surface_3
        """,
        """
        ffffff:input d6d6d6:surface_2 c8c8c8:surface_3 bcbcbc:surface_3 ?:=
        """,
        """
        262626:sidebar 333333:surface 444444:line 2a2a2a:input
        """,
        """
        1e1e1e:bg eeeeee:text bbbbbb:muted 888888:muted
        """,
        """
        4a4a4a:line 484848:line 404040:surface_3 4c4c4c:surface_3
        """,
        """
        2a2a2a:input 2a2a2a:surface_2 404040:surface_3 4c4c4c:surface_3 ?:=
        """,
    ),
    "effectcraft": (
        """
        121212:bg 1f1f1f:sidebar 232323:surface 9a9a9a:muted e3e3e3:text 2d8ceb:link 2d8ceb:strong
        4aa0f5:strong c8c8c8:text 9a9a9a:muted 8c8c8c:muted b4b4b4:text f0f0f0:text 303030:surface_3
        454545:surface_3 171717:input 3a3a3a:line 343434:line 232323:surface_2 272727:surface_2
        3a3a3a:surface_3 3d8ff5:link 1b1b1b:bg 232323:sidebar 707070:muted 9a9a9a:muted 2d8ceb:link
        4a4a4a:surface_3 3ca64c:= 3a6fd8:= a8a8a8:muted 3d8ff5:link 1a1a1a:bg 3d8ff5:link e04a3c:= 000000:=
        e89a2c:= 2a2a2a:sidebar 2f3a52:surface_3 2a2a2a:surface_2 191919:input 555555:surface_3
        5c5c5c:surface_3 1a1a1a:bg e87c5c:link ?:= ?:= ?:= ?:= ?:= ?:=
        """,
        """
        b4b4b4:bg d6d6d6:sidebar e6e6e6:surface 5a5a5a:muted 141414:text
        """,
        """
        3c3c3c:text 101010:text d0d0d0:surface_3 c0c0c0:surface_3 fafafa:input aaaaaa:line c8c8c8:line
        e6e6e6:surface_2 dedede:surface_2 aac8f0:surface_3
        """,
        """
        d8d8d8:sidebar b0cfec:surface_3 c2c2c2:surface_2 f2f2f2:input 9a9a9a:surface_3 949494:surface_3
        f2f2f2:bg
        """,
    ),
    "figcraft": (
        """
        ffffff:bg ffffff:surface f5f5f5:bg e6e6e6:line d9d9d9:line 1e1e1e:text 6e6e6e:muted 848484:muted
        1e1e1e:text 757575:muted f5f5f5:surface_3 e6e6e6:surface_3 f5f5f5:input e6e6e6:line ?:strong ?:strong
        00ad78:strong ?:white 007a56:link ?:= ?:= e0fbf1:surface_3 f1fcf7:surface_3 8638f0:= f1e9ff:= f8f4ff:=
        f24822:bad ?:= ffcd29:= f24822:= f2488c:= ffffff:= e8e8e8:sidebar ffffff:surface_3 ?:= 1e1e1e:surface
        ffffff:text ?:strong 9a9a9a:muted 007a56:link
        """,
        """
        2c2c2c:bg 2c2c2c:surface 1e1e1e:bg 444444:line 555555:line ffffff:text d0d0d0:text 888888:muted
        ffffff:text d0d0d0:text 383838:surface_3 444444:surface_3 383838:input 4d4d4d:line ?:strong ?:strong
        52e9b7:strong ?:white 52e9b7:link ?:= ?:= 164236:surface_3 12372d:surface_3 d27cff:= 3e3052:= 362b47:=
        f24822:bad ?:=
        """,
        """
        ffcd29:= f24822:= f2488c:= ffffff:=
        """,
        """
        1e1e1e:sidebar 2c2c2c:surface_3 ?:= 1e1e1e:surface ffffff:text ?:strong 9a9a9a:muted ?:=
        """,
        """
        757575:muted f5f5f5:surface_3 e6e6e6:surface_3 f5f5f5:input 1e1e1e:text 6e6e6e:muted 848484:muted
        1e1e1e:text ffffff:surface f5f5f5:bg e6e6e6:line d9d9d9:line
        """,
        """
        164236:surface_3 12372d:surface_3 d27cff:= 3e3052:= d0d0d0:text 383838:surface_3 444444:surface_3
        383838:input ffffff:text d0d0d0:text 888888:muted ffffff:text 2c2c2c:surface 1e1e1e:bg 444444:line
        555555:line f24822:bad 087d4f:= ffcd29:= f24822:= 1e1e1e:surface ffffff:text 00875f:strong
        9a9a9a:muted
        """,
    ),
    "filmcraft": (
        """
        000000:bg 1d1d1d:sidebar 1d1d1d:surface 1d1d1d:sidebar b0b0b0:text d1d1d1:text 5794ec:link
        2f6bdf:strong 3f7ce8:strong d1d1d1:text b0b0b0:muted 6e6e6e:muted b0b0b0:text d1d1d1:text
        2c2c2c:surface_3 4b4b4b:surface_3 0e0e0e:input 303030:line 303030:line 212121:surface_2
        333333:surface_3 4096f3:link 3a3a3a:surface_3 3a3a46:surface_2 242424:surface_2 101010:input
        505050:edge 2a2a2a:surface_3 e0e0e0:text b0b0b0:muted 181818:input 2c2c2c:line 444444:line e0e0e0:text
        909090:muted 000000:input 141414:input 303030:= 161616:bg 606060:line 909090:muted 5a5a5a:edge
        303030:input 606060:muted c0c0c0:text f0f0f0:text e8e8e8:text 707070:muted ffffff:text 191919:input
        2a2a2a:line 333333:line d0d0d0:text d4d4d4:text 1d1d1d:surface 8a8a8a:line 4a4a4a:edge 6a6a6a:edge
        2a2a2a:surface_3 4b4b4b:line 23202a:surface_2 4b4b4b:edge 6a6a6a:edge 505050:edge 2a2a2a:bg 1d1d1d:bg
        1d1d1d:surface 1d1d1d:surface 1d1d1d:sidebar 1d1d1d:sidebar 8d8d8d:muted b0b0b0:text 5895ec:link
        265bc1:strong 3f3f3f:surface_3 ebebeb:text e34850:= f0f04f:= 2d9d78:= 1d1d1d:surface
        """,
        """
        141414:bg 323232:sidebar 323232:surface 323232:sidebar
        """,
        """
        323232:bg 323232:surface 323232:surface 323232:sidebar 323232:sidebar
        """,
        """
        b4b4b4:bg d6d6d6:sidebar e8e8e8:surface e8e8e8:sidebar 5a5a5a:muted 141414:text
        """,
        """
        222222:text 5a5a5a:muted 8c8c8c:muted 3c3c3c:text
        """,
        """
        d2d2d2:surface_3 c4c4c4:surface_3 fafafa:input aaaaaa:edge c8c8c8:line e0e0e0:surface_2
        aac8f0:surface_3
        """,
        """
        c4c4c4:surface_3 becbe0:surface_2 dadada:surface_2 c4c4c4:input 969696:edge cdcdcd:surface_3
        323232:text 555555:muted f5f5f5:input d2d2d2:line aaaaaa:line 323232:text 646464:muted cdcdcd:input
        dadada:input 9b9b9b:= c4c4c4:bg 969696:line 646464:muted 8c8c8c:edge c4c4c4:input 969696:muted
        555555:text 222222:text 323232:text 8c8c8c:muted 323232:text f5f5f5:input d2d2d2:line aaaaaa:line
        323232:text 3c3c3c:text e8e8e8:surface 6e6e6e:line bebebe:line 8c8c8c:edge d2d2d2:surface_3
        aaaaaa:line
        """,
        """
        ded7e9:surface_2 969696:edge 828282:muted 969696:edge bebebe:bg
        """,
        """
        d2d2d2:bg dedede:surface e4e4e4:surface d6d6d6:sidebar e2e2e2:sidebar
        """,
    ),
    "gridcraft": (
        """
        f3f3f3:bg ffffff:surface e3e3e3:line 242424:text
        """,
        """
        616161:muted b0b0b0:muted 107c41:strong 0b5e31:strong
        """,
        """
        dff1e6:surface_3 ebebeb:surface_3 dddddd:surface_3 e0e0e0:line
        """,
        """
        f8f8f8:sidebar 424242:text d6d6d6:line e1e1e1:surface_3
        """,
        """
        0b5e31:link c8e6d3:surface_3 ?:= ?:=
        """,
        """
        ffffff:input d1d1d1:line f3f3f3:sidebar ffffff:surface_3
        """,
        """
        ffffff:surface ?:= c42b1c:bad 1e8e3e:good
        """,
        """
        fff4ce:surface_2 f0c36e:line eaf2fb:surface_2 b9d2ec:line ffffff:=
        """,
        """
        292929:bg 333333:surface 404040:line eeeeee:text
        """,
        """
        b0b0b0:muted 707070:muted 5cc587:strong 3fa86c:strong
        """,
        """
        234531:surface_3 424242:surface_3 4d4d4d:surface_3 484848:line
        """,
        """
        303030:sidebar cccccc:text 454545:line 454545:surface_3
        """,
        """
        6fd39a:link 2e553e:surface_3 ?:= ?:=
        """,
        """
        1f1f1f:input 505050:line 292929:sidebar 3a3a3a:surface_3
        """,
        """
        303030:surface ?:= ff9585:bad 4cc26b:good
        """,
        """
        4a3f1e:surface_2 7a6730:line 243344:surface_2 3b5572:line
        """,
    ),
    "lightcraft": (
        """
        1c1c1c:bg 121212:bg cfcfcf:bg ececec:bg 0f0f0f:bg 080808:bg d9d9d9:bg f2f2f2:bg 1c1c1c:surface
        121212:surface cbcbcb:surface e8e8e8:surface 2d2d2d:surface_3 262626:surface_3 b4b4b4:surface_3
        d2d2d2:surface_3 252525:surface_2 1d1d1d:surface_2 a6a6a6:surface_2 bcbcbc:surface_2 ffffff:text
        ffffff:text 141414:text 141414:text 000000:bg 000000:bg ffffff:bg ffffff:bg c0c0c0:muted c0c0c0:muted
        4a4a4a:muted 4a4a4a:muted 1c1c1c:line 0e0e0e:line c4c4c4:line e0e0e0:line 222222:input 161616:input
        f6f6f6:input ffffff:input 3c3c3c:edge 333333:edge b8b8b8:edge cccccc:edge 242424:surface_2
        191919:surface_2 f2f2f2:surface_2 ffffff:surface_2 4c4c4c:edge 404040:edge b0b0b0:edge c6c6c6:edge
        3a3a3a:surface_3 2e2e2e:surface_3 d2d2d2:surface_3 ebebeb:surface_3 3f3f3f:surface_3 343434:surface_3
        c4c4c4:surface_3 dedede:surface_3 3f3f3f:surface_3 343434:surface_3 cacaca:surface_3 e2e2e2:surface_3
        e2e2e2:text e2e2e2:text 1c1c1c:text 161616:text bcbcbc:muted bcbcbc:muted 383838:muted 343434:muted
        8e8e8e:faint 8e8e8e:faint 6a6a6a:faint 707070:faint 5c5c5c:disabled 5c5c5c:disabled a2a2a2:disabled
        ababab:disabled 9a9a9a:muted 9a9a9a:muted 555555:muted 585858:muted 5a5a5a:edge 5a5a5a:edge
        a8a8a8:edge bdbdbd:edge a0a0a0:muted a0a0a0:muted 5e5e5e:muted 606060:muted e0e0e0:text e0e0e0:text
        262626:text 202020:text d8d8d8:text d8d8d8:text 3a3a3a:text 3a3a3a:text f0f0f0:text f0f0f0:text
        2a2a2a:text 2a2a2a:text e04a4a:bad e04a4a:bad c83434:bad c83434:bad e3a83c:warn e3a83c:warn
        b0761a:warn b0761a:warn
        """,
        """
        0165dd:strong 0165dd:strong 0a62d0:strong 0a62d0:strong ?:= 5c5c5c:disabled ?:= 5c5c5c:disabled ?:=
        a2a2a2:disabled ?:= ababab:disabled ?:= 8e8e8e:faint ?:= 8e8e8e:faint ?:= 6a6a6a:faint ?:=
        707070:faint ?:= bcbcbc:muted ?:= bcbcbc:muted ?:= 383838:muted ?:= 343434:muted ?:= e2e2e2:text ?:=
        e2e2e2:text ?:= 1c1c1c:text ?:= 161616:text ?:= 3f3f3f:surface_3 ?:= 343434:surface_3 ?:=
        c4c4c4:surface_3 ?:= dedede:surface_3 ?:= 3a3a3a:surface_3 ?:= 2e2e2e:surface_3 ?:= d2d2d2:surface_3
        ?:= ebebeb:surface_3 ?:= 4c4c4c:edge ?:= 404040:edge ?:= b0b0b0:edge ?:= c6c6c6:edge ?:=
        242424:surface_2 ?:= 191919:surface_2 ?:= f2f2f2:surface_2 ?:= ffffff:surface_2 ?:= 3c3c3c:edge ?:=
        333333:edge ?:= b8b8b8:edge ?:= cccccc:edge ?:= 222222:input ?:= 161616:input ?:= f6f6f6:input ?:=
        ffffff:input 232323:sidebar 181818:sidebar dcdcdc:sidebar f0f0f0:sidebar ?:= 1c1c1c:line ?:=
        0e0e0e:line ?:= c4c4c4:line ?:= e0e0e0:line ?:= 1c1c1c:bg ?:= 121212:bg ?:= cfcfcf:bg ?:= ececec:bg
        2d2d2d:surface 1e1e1e:surface e6e6e6:surface fafafa:surface
        """,
        """
        2d2d2d:surface 1c1c1c:bg 0f0f0f:bg 1c1c1c:surface 2d2d2d:surface_3 252525:surface_2 ffffff:text
        000000:bg c0c0c0:muted 1c1c1c:line 232323:sidebar 101217:= 7a7e88:= ff4638:= 34e054:= 3c60ff:=
        222222:input 3c3c3c:edge 242424:surface_2 4c4c4c:edge 3a3a3a:surface_3 3f3f3f:surface_3
        3f3f3f:surface_3 e2e2e2:text bcbcbc:muted 8e8e8e:faint 5c5c5c:disabled 9a9a9a:muted 5a5a5a:edge
        a0a0a0:muted e0e0e0:text 0165dd:strong
        """,
    ),
    "soundcraft": (
        """
        1e1e1e:bg 252526:surface 2c2c2d:surface 1e1e1f:sidebar 181819:sidebar 0e0e0e:line 404042:line ?:=
        d6d6d6:text 969698:muted 101010:= c4c4c6:text 040404:input 68dc78:good c8c8c8:text 4084c4:strong
        285c92:strong 5cc46c:= 0a1e0c:= 62c470:= 3a3a3c:surface_2 4e4e50:surface_3 141414:line d0d0d0:=
        e8e8e8:= 282829:sidebar 282829:sidebar b2b2b4:text 606062:muted 348058:= 2c6c8c:= 2e2e30:sidebar
        242425:bg 282829:surface_2 343436:line 424246:line ?:= e83c32:= e6e6e6:text 8c8c8e:muted dec434:=
        e89428:= d6342e:= 46aa5a:= 60c86e:= dc463c:= e6aa32:= a078dc:= 3cc850:= e6d23c:= e63228:= 0c0c0c:input
        2e2e30:surface 242426:surface 1c1c1d:input f0f0f0:text 161617:sidebar 080808:line 142416:= f67066:=
        ec9426:= 5cc46c:= 56a2ee:= b086ee:= 1e3220:surface_2 323232:line 282828:line 404042:edge
        344660:surface_3 c8c8c8:text 000000:input 343a42:surface_3 363a40:surface_3 ececec:text 1e1e1f:bg
        121213:bg ffffff:text 080808:input 3c1414:= 1a1a1c:surface_3 96969a:muted e6e6e6:text c8c8c8:text
        2b2b2b:input 272727:input
        """,
        """
        b8babe:bg ccced2:surface d8dade:surface c2c4c8:sidebar d0d2d6:sidebar 64676d:line 96999f:line ?:=
        18191c:text 44464c:muted 101114:= 1e2024:text e0e2e4:input 126c28:good 36393f:text 3e74b4:strong
        2b5891:strong 4b9e58:= ffffff:= 266a34:= d6d8dc:surface_2 c8cbd0:surface_3 6c6f75:line ecedef:=
        e0e8f4:= c6c8cc:sidebar c6c8cc:sidebar 303238:text 6c6f76:muted 5c9c70:= 5090ac:= babdc2:sidebar
        d2d4d8:bg caccd0:surface_2 bcbfc4:line a2a6ac:line ?:= d2302a:= 232428:text 6e7177:muted b29114:=
        c26a16:= be2a26:= 2d7e40:= 348e44:= be322d:= b47a18:= 7650aa:= 24a03a:= bea214:= c32a23:= 787b81:input
        c6c8cc:surface d2d4d8:surface c2c4c9:input 1e2026:text ccced2:sidebar 76797f:line cad4cc:= bc302a:=
        b05e04:= 2c803e:= 3e74b4:= 7c52b2:= c0d4c6:surface_2 76797f:line bcbfc4:line acafb5:edge
        aec4e2:surface_3 565960:muted e0e2e4:input b8c8e0:surface_3 b8c8e0:surface_3 18191c:text c8cace:bg
        c6c8cc:bg 282a30:text 34363a:input 5c3636:= e8e9ec:surface_3 747880:edge 1e2026:text 383a40:text
        d4d6da:input c6c8cd:input
        """,
    ),
}

# The light and the dark colour of the same thing, side by side in the code.
PAIRS = {
    "deckcraft": """
        f5f5f5/262626:sidebar ffffff/333333:surface e3e3e3/444444:line ebebeb/2a2a2a:input f0f0f0/1e1e1e:bg
        242424/eeeeee:text 5c5c5c/bbbbbb:muted 999999/888888:muted d6d6d6/4a4a4a:line e1e1e1/484848:line
        ebebeb/404040:surface_3 dedede/4c4c4c:surface_3 e6e6e6/474747:surface_3 d95a1a/f26b1d:strong
        c24e14/f58a4b:link ffffff/2a2a2a:input d6d6d6/2a2a2a:surface_2 c8c8c8/404040:surface_3
        bcbcbc/4c4c4c:surface_3
    """,
    "gridcraft": """
        ffffff/333333:surface e3e3e3/404040:line 242424/eeeeee:text 616161/b0b0b0:muted
        b0b0b0/707070:muted 107c41/5cc587:strong 0b5e31/3fa86c:strong dff1e6/234531:surface_3
        ebebeb/424242:surface_3 dddddd/4d4d4d:surface_3 e0e0e0/484848:line dedede/3a3a3a:bg
        f8f8f8/303030:sidebar 424242/cccccc:text d6d6d6/454545:line e1e1e1/454545:surface_3 0b5e31/6fd39a:link
        c8e6d3/2e553e:surface_3 ffffff/1f1f1f:input d1d1d1/505050:line f3f3f3/292929:sidebar
        ffffff/3a3a3a:surface_3 ffffff/303030:surface c42b1c/ff9585:bad 1e8e3e/4cc26b:good
        fff4ce/4a3f1e:surface_2 f0c36e/7a6730:line eaf2fb/243344:surface_2 b9d2ec/3b5572:line
    """,
}

# Colours that mean the same thing wherever the code loads them.
LOOSE = {
    "cadcraft": """
        3b4453:sidebar 313844:sidebar 3c4452:surface 4e5a6e:surface_3 505a6d:surface_2 5c677c:surface_3
        232930:line d7dbe0:text 878d96:muted cfd4db:text 4fa3f7:link 3d8bfd:strong 555f70:line 8fc1ff:link
        2f5ea8:surface_3 2b313b:surface 3a4250:surface_2 ffd080:warn e4e7eb:sidebar d5d9df:sidebar
        eef0f3:surface c8d3e2:surface_3 dce0e6:surface_2 cbd2dc:surface_3 b3bac4:line 1d232b:text 47505c:muted
        626a76:muted 343c48:text 1b6fd6:link 2f7cf6:strong b6d3fb:surface_3 a9b0ba:line 1559c0:link
        cfe0fa:surface_3 fbfcfd:surface e3e8ef:surface_2 8a5300:warn 2d2d2d:surface_2 1b1b1b:surface
        3c3c3c:surface_3 464646:surface_3 373737:surface_3 8c8c8c:muted b4b4b4:text f0f0f0:text d2d2d2:text
    """,
    "craft-anything": """
        101014:sidebar 121316:bg 1b1c1f:surface 343436:line 222325:surface_2 222326:input 6c6c6c:edge
        2a2b2e:surface_2 333437:surface_3 f2f1ee:text b3b3b2:muted 8d8d8d:faint a8a8a6:muted 1659c4:strong
        2d81ff:strong 74aaff:link 242527:line ff6259:bad e0a23a:warn 5bbf8f:good 060607:input
    """,
    "deckcraft": """
        c24e14:link f5f5f5:sidebar ebebeb:surface_3 2d2d2d:surface_2 3c3c3c:surface_3 464646:surface_3
        373737:surface_3 b4b4b4:text d2d2d2:text
    """,
    "effectcraft": """
        121212:bg 232323:surface e3e3e3:text 4aa0f5:strong c8c8c8:text 8c8c8c:muted b4b4b4:text f0f0f0:text
        303030:surface_3 454545:surface_3 3a3a3a:line 343434:line 1b1b1b:bg 707070:muted 4a4a4a:surface_3
        1a1a1a:bg 2a2a2a:surface_2 555555:surface_3 2d2d2d:surface_2 3c3c3c:surface_3 464646:surface_3
        d2d2d2:text
    """,
    "figcraft": """
        2c2c2c:surface 4d4d4d:line 52e9b7:link 00ad78:strong e0fbf1:surface_3 f1fcf7:surface_3
        164236:surface_3 12372d:surface_3 e8e8e8:sidebar 007a56:link 00875f:strong 02da96:strong 07352a:white
        1e1e1e:bar_or_ink d0d0d0:text 888888:muted 383838:surface_3 2d2d2d:surface_2 1b1b1b:surface
        3c3c3c:surface_3 464646:surface_3 373737:surface_3 b4b4b4:text d2d2d2:text
    """,
    "filmcraft": """
        dedede:text 4096f3:link 5794ec:link b0b0b0:muted 6e6e6e:muted 4b4b4b:surface_3 0e0e0e:input
        505050:edge 2a2a2a:surface_2 181818:input 161616:bg 5a5a5a:edge d0d0d0:text 6a6a6a:edge 3f7ce8:strong
        303030:line 333333:surface_3 323232:surface 2d2d2d:surface_2 1b1b1b:surface 3c3c3c:surface_3
        464646:surface_3 373737:surface_3 b4b4b4:text f0f0f0:text d2d2d2:text
    """,
    "gridcraft": """
        eeeeee:text 292929:sidebar 242424:text f3f3f3:sidebar 303030:surface 1f1f1f:input 3a3a3a:surface_3
        505050:line 4d4d4d:surface_3 424242:surface_3 454545:line 5cc587:strong 234531:surface_3
        ebebeb:surface_3 dddddd:surface_3 dff1e6:surface_3 d1d1d1:line dedede:bg f8f8f8:sidebar
        2d2d2d:surface_2 1b1b1b:surface 3c3c3c:surface_3 464646:surface_3 373737:surface_3 8c8c8c:muted
        b4b4b4:text f0f0f0:text d2d2d2:text
    """,
    "lightcraft": """
        2d2d2d:surface 3c3c3c:edge a0a0a0:muted 0165dd:strong 252525:surface_2 232323:sidebar 222222:input
        242424:surface_2 4c4c4c:edge 3a3a3a:surface_3 3f3f3f:surface_3 e2e2e2:text bcbcbc:muted 8e8e8e:muted
        9a9a9a:muted e0e0e0:text 1b1b1b:surface 464646:surface_3 373737:surface_3 8c8c8c:muted b4b4b4:text
        d2d2d2:text
    """,
    "soundcraft": """
        1e1e1e:bg 252526:surface 2c2c2d:surface 1e1e1f:sidebar 181819:sidebar 0e0e0e:line 404042:line
        d6d6d6:text 969698:muted c4c4c6:text 040404:input 68dc78:good c8c8c8:text 4084c4:strong 285c92:strong
        3a3a3c:surface_2 4e4e50:surface_3 282829:sidebar b2b2b4:text 606062:muted 2e2e30:sidebar 242425:bg
        343436:line 424246:line e6e6e6:text 8c8c8e:muted 0c0c0c:input 242426:surface 1c1c1d:input f0f0f0:text
        161617:sidebar 080808:line 1e3220:surface_2 323232:line 344660:surface_3 343a42:surface_3
        363a40:surface_3 ececec:text 121213:bg 1a1a1c:surface_3 96969a:muted 2b2b2b:input 272727:input
        b8babe:bg ccced2:surface d8dade:surface c2c4c8:sidebar d0d2d6:sidebar 64676d:line 96999f:line
        18191c:text 44464c:muted 1e2024:text e0e2e4:input 126c28:good 36393f:text 3e74b4:strong 2b5891:strong
        d6d8dc:surface_2 c8cbd0:surface_3 6c6f75:line c6c8cc:sidebar 303238:text 6c6f76:muted babdc2:sidebar
        d2d4d8:bg caccd0:surface_2 bcbfc4:line a2a6ac:line 232428:text 6e7177:muted 787b81:input c2c4c9:input
        1e2026:text 76797f:line c0d4c6:surface_2 acafb5:edge aec4e2:surface_3 565960:muted b8c8e0:surface_3
        c8cace:bg 282a30:text 34363a:input e8e9ec:surface_3 747880:edge 383a40:text d4d6da:input c6c8cd:input
        2d2d2d:surface_2 1b1b1b:surface 3c3c3c:surface_3 464646:surface_3 373737:surface_3 8c8c8c:muted
        b4b4b4:text d2d2d2:text
    """,
}

# A colour written as text, by two instructions that take 4 letters each: the end of it first.
TEXTS = {"filmcraft": (b"\xc7\x40\x036bdf\xc7\x00#2f6", "strong")}
