# NinjaTelegram Portable 0.1.0

개인용 NinjaTelegram 0.0.10에서 분리한 사본입니다. 설치만 해서는 수집, 저장, 예약, 발송이 시작되지 않습니다.

1. 본인의 전용 Telegram 봇을 준비해 기록에 동의한 일반 그룹/슈퍼그룹에만 추가합니다. NINJATELEGRAM_BOT_USERNAME을 설정하고, 호스트의 승인된 api.telegram.org 전용 Network Secret에 NINJATELEGRAM_BOT_TOKEN을 등록합니다. 평문 토큰은 채팅·명령줄·설정 파일·ZIP에 넣지 마세요. 호스트가 해당 방식의 Secret 전달을 지원해야 합니다.
2. telegram-probe의 --identity로 일치한 자기 봇의 숫자 ID를 확인한 뒤 NINJATELEGRAM_BOT_ID를 설정합니다. 그룹 조회는 우선 --demo로 시험할 수 있습니다.
3. Notion 보관은 별도 설정입니다. 최상위 비공개 페이지에 DB를 만들고 이름(제목), 대화방(텍스트), 기록월(날짜) 속성을 준비합니다. NINJATELEGRAM_NOTION_ROOT_ID, NINJATELEGRAM_NOTION_DATABASE_ID, NINJATELEGRAM_NOTION_DATA_SOURCE_ID에 본인 항목을 지정합니다. 자신의 Notion 연결 또는 인증된 ntn을 별도로 사용합니다. 상위 페이지·DB·월별 페이지의 공유 대상과 웹 공개 상태를 확인하세요. 본인만 열람할 수 있을 때에만 보관합니다. --check-publication은 초대자 확인을 대신하지 않습니다. --confirmed-private은 실제 확인 후에만 사용하세요.
4. 기록이 승인된 방의 음수 ID만 NINJATELEGRAM_ARCHIVE_ROOM_IDS에 쉼표로 연결해 지정합니다. 빈 목록이면 보관하지 않습니다. 보관 시작 시각을 초·시간대가 있는 ISO 8601로 지정합니다. 미확인 첫 묶음 최대 100건, 최대 24시간의 Bot API 대기열만 읽으므로 전체 대화 기록을 보장하지 않습니다. 기본 실행은 offset·웹훅을 바꾸지 않습니다. 발송은 미리보기와 사용자의 명시 승인 뒤에만 실행합니다.

Portable 및 Codex 호환 매니페스트 포함. Python 3.9 이상, 호환 실행 환경 필요. 종전 개인용 DB와 기록은 포함하지 않으며 이관 용도가 아닙니다.

## 다른 저장소나 AI에 붙이기

[이식 가이드와 복사할 에이전트 지침](docs/PORTING.ko.md)을 참고하세요. Google Drive, Box, Claude, Antigravity 연결은 이 릴리스에 포함되거나 검증된 기능이 아닙니다.
