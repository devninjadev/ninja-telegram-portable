---
name: telegram-probe
description: NinjaTelegram의 무인증 통신 진단, 전용 봇 getMe 신원 확인. 방이나 메시지 조회에는 telegram-monitor를 사용한다.
---

사용자가 지정한 검사 하나만 실행한다. 앞 단계가 성공해도 다음 단계로 자동 진행하지 않는다. 봇 인증용 요청은 api.telegram.org의 HTTPS getMe로 제한한다. 토큰과 자리표시자를 보거나 채팅·파일·명령행으로 받지 않는다. URL, 요청·응답 원문, 환경변수 값과 예외 메시지를 출력하지 않는다.

- 무인증 연결 진단은 `python3 -I -B scripts/probe.py`를 한 번 실행한다. 이 모드만 가짜 토큰으로 GET과 POST, MTProto와 WebSocket을 검사한다. 대상은 api.telegram.org, venus.web.telegram.org, Telegram DC2의 443 포트다. 도메인 제한을 변경하지 않는다. 40초에 중단한다. `expected_api_rejection`은 가짜 값 거절, `resPQ_nonce_matched`는 초기 응답 일치, `binary_upgrade_only`는 소켓 전환만 확인한 결과다.
- 사용자가 봇 인증을 요청하면 승인된 환경에서 `python3 -I -B scripts/identity.py --identity`만 실행한다. 설정된 NINJATELEGRAM_BOT_USERNAME과 응답을 대조한다. 봇 숫자 ID를 확인한 이후에는 `--bot-id "$NINJATELEGRAM_BOT_ID"`도 전달한다. 불일치하면 중단한다.

동봉 스크립트를 원형 그대로 사용한다. Cloud에서 경로가 없으면 이 스킬의 같은 경로 리소스를 읽는다. 소스 문자열만 제공되는 경우 아래 SHA-256과 UTF-8 원문이 일치할 때만 메모리에서 해당 모드로 실행한다. 변수 조회는 스크립트에 맡긴다. 원본이나 실행 도구가 없거나 해시가 다르면 중단하고 원인을 알린다. 임의로 코드를 재구성하지 않는다. JSON 요청은 표준 출력을 그대로 반환한다.

- `scripts/identity.py` SHA-256 `e3d0caab1169aa9234d172681299b92f4b49467b2929e0704207f50ac1599655`
- `scripts/probe.py` SHA-256 `dd1e4ff24be3de70d01a790319328cce3acff4de2230b8feedf4a92aca721ace`
