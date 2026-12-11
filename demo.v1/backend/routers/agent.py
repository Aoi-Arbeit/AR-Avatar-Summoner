from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from .. import schemas, crud, database

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])


@router.post("/generate-preset", response_model=schemas.GeneratePresetResponse)
def generate_preset(req: schemas.GeneratePresetRequest):
    """
    クリエイター支援Agent: 自然言語指示からパーツ構成と性格設定を自動生成。
    ここではルールベースの簡易実装。将来的にLLM連携に置き換え予定。

    VRoid / VRM 前提の意味付け:
      - face      : 表情ID（1:ニュートラル / 2:笑顔 / 3:リラックス / 4:驚き / 5:困り顔）
      - hair_color: 髪色（VRM の hair マテリアルへ適用）
      - vrm_id    : 使用モデル（frontend/src/vrm.ts のカタログ ID）
      - body / hair / accessories は VRM には反映されないため固定値を返す
    """
    instruction = req.instruction.lower()

    parts_config = schemas.PartsConfig(face=1, body=1, hair=1, accessories=[], hair_color="#FF8FB3", vrm_id="avatar-a")
    persona = schemas.AgentPersona()

    if "クール" in instruction or "cyber" in instruction or "サイバー" in instruction:
        parts_config = schemas.PartsConfig(face=1, body=1, hair=1, accessories=[], hair_color="#37D0FF", vrm_id="avatar-b")
        persona = schemas.AgentPersona(
            character_name="レイ",
            personality="クールで落ち着いている",
            first_person="ボク",
            speaking_style="簡潔で事務的な口調",
        )
    elif "魔法" in instruction or "fantasy" in instruction or "ファンタジー" in instruction:
        parts_config = schemas.PartsConfig(face=2, body=1, hair=1, accessories=[], hair_color="#FF7AD1", vrm_id="avatar-c")
        persona = schemas.AgentPersona(
            character_name="リィン",
            personality="神秘的で知的な魔法使い",
            first_person="私",
            speaking_style="やや古風な口調",
        )
    elif "エレガント" in instruction or "上品" in instruction or "お嬢様" in instruction:
        parts_config = schemas.PartsConfig(face=3, body=1, hair=1, accessories=[], hair_color="#D9C08A", vrm_id="avatar-b")
        persona = schemas.AgentPersona(
            character_name="レディ",
            personality="おっとり上品",
            first_person="私",
            speaking_style="丁寧語で話す",
        )
    elif "無口" in instruction or "探偵" in instruction or "クール系" in instruction:
        parts_config = schemas.PartsConfig(face=5, body=1, hair=1, accessories=[], hair_color="#7A8BA8", vrm_id="avatar-b")
        persona = schemas.AgentPersona(
            character_name="タン",
            personality="無口で観察眼が鋭い",
            first_person="ボク",
            speaking_style="短く端的に話す",
        )
    elif "ツンデレ" in instruction:
        parts_config = schemas.PartsConfig(face=1, body=1, hair=1, accessories=[], hair_color="#F07B7B", vrm_id="avatar-c")
        persona = schemas.AgentPersona(
            character_name="ツナ",
            personality="素直になれないが根は優しい",
            first_person="わたし",
            speaking_style="「べ、別に〜」が口癖",
        )
    elif "驚き" in instruction or "パチパチ" in instruction or "うるさい" in instruction:
        parts_config = schemas.PartsConfig(face=4, body=1, hair=1, accessories=[], hair_color="#F9C74F", vrm_id="avatar-c")
        persona = schemas.AgentPersona(
            character_name="パチ",
            personality="何にでも驚く素直な子",
            first_person="ぼく",
            speaking_style="感嘆詞が多い",
        )
    elif "明るい" in instruction or "元気" in instruction or "ポジティブ" in instruction:
        parts_config = schemas.PartsConfig(face=2, body=1, hair=1, accessories=[], hair_color="#FF8FB3", vrm_id="avatar-c")
        persona = schemas.AgentPersona(
            character_name="ヒナ",
            personality="明るくて好奇心旺盛",
            first_person="わたし",
            speaking_style="語尾に「だよ！」",
        )
    elif "爽やか" in instruction or "summer" in instruction or "夏" in instruction:
        parts_config = schemas.PartsConfig(face=2, body=1, hair=1, accessories=[], hair_color="#35D0A0", vrm_id="avatar-a")
        persona = schemas.AgentPersona(
            character_name="ソラ",
            personality="好奇心旺盛で明るいアウトドア派",
            first_person="ボク",
            speaking_style="語尾に「〜だね！」 「〜しようよ！」をよく使う",
        )

    return schemas.GeneratePresetResponse(parts_config=parts_config, persona=persona)


@router.post("/interact", response_model=schemas.AgentActionResponse)
def interact_with_character(req: schemas.InteractRequest, db: Session = Depends(database.get_db)):
    """
    空間認識・行動決定Agent: ユーザーの発話とカメラ画像から、キャラクターの返答と3Dモーションを決定する。
    """
    character = crud.get_character_by_id(db, req.character_id)
    if not character:
        raise HTTPException(status_code=404, detail="キャラクターが見つかりません")

    persona = character.agent_persona or {}
    personality = persona.get("personality", "元気なキャラクター")
    first_person = persona.get("first_person", "私")

    # 簡易ルールベース応答（MVP版。将来的にLLM連携に置き換え）
    scene = req.scene_description or ""
    message = req.user_message or ""

    if "パソコン" in scene or "デスク" in scene:
        reply_text = f"{first_person}は、{scene}で作業中だね！がんばって！"
        animation = "cheer"
        expression = "happy"
    elif "こんにちは" in message or "hello" in message.lower():
        reply_text = f"こんにちは！{first_person}だよ！よろしくね！"
        animation = "wave"
        expression = "happy"
    elif "ありがとう" in message:
        reply_text = "どういたしまして！また話しかけてね！"
        animation = "idle"
        expression = "happy"
    else:
        reply_text = f"{scene}、いい場所だね！{first_person}はここにいるよ！"
        animation = "idle"
        expression = "neutral"

    return schemas.AgentActionResponse(
        reply_text=reply_text,
        animation_clip=animation,
        expression=expression,
    )
