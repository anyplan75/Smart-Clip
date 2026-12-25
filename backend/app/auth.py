# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""나중에 로그인·라이선스 검사를 붙일 자리입니다. 지금은 집/현장 로컬 사용을 허용합니다."""

from fastapi import Request


def check_access(_request: Request) -> bool:
    # 배포용 인증을 붙일 때 이 함수만 바꾸면 됩니다.
    return True
