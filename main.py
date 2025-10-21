import discord
import aiohttp
from bs4 import BeautifulSoup
import re
import json
import html
import os
from dotenv import load_dotenv
import datetime
import asyncio # wait_forのタイムアウト処理に必要

# ---------------------------------
# Botの初期設定
# ---------------------------------
intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

load_dotenv()
BOT_TOKEN = os.getenv('DISCORD_BOT_TOKEN')
NICOVIDEO_COOKIES = os.getenv('NICOVIDEO_COOKIES', 'nico_over18=1') # デフォルト値を追加

def format_count_jp(num):
    if not isinstance(num, (int, float)):
        return num
    
    if num < 10_000:
        return f"{num:,}"
    elif num < 100_000_000:
        return f"{num / 10_000:.1f}万"
    else:
        return f"{num / 100_000_000:.1f}億"

# ---------------------------------
# Botのメイン処理
# ---------------------------------
@client.event
async def on_ready():
    print(f'Logged in as {client.user}')
    client.session = aiohttp.ClientSession()

@client.event
async def on_message(message):
    if message.author == client.user:
        return

    niconico_pattern = r'https?://(?:(?:www|sp)\.)?nicovideo\.jp/watch/(sm|so|nm)\d+'
    match = re.search(niconico_pattern, message.content)

    if match:
        video_url = match.group(0)

        # 送信したメッセージを後で使うために変数に入れておく
        bot_reply_message = None
        try:
            await message.edit(suppress=True)

            headers = {
                'User-Agent': 'Googlebot/2.1',
                'Cookie': NICOVIDEO_COOKIES
            }
            async with client.session.get(video_url, headers=headers) as response:
                response.raise_for_status()
                html_text = await response.text()
            
            soup = BeautifulSoup(html_text, 'html.parser')

            server_response_tag = soup.find('meta', {'name': 'server-response'})
            if not server_response_tag or not server_response_tag.get('content'):
                raise ValueError("server-responseメタタグが見つかりませんでした。")
            
            json_data_str_decoded = html.unescape(server_response_tag['content'])
            json_data = json.loads(json_data_str_decoded)

            data_root = json_data.get('data', {})
            # 構造の揺れに対応
            if 'response' in data_root:
                video_info = data_root.get('response', {}).get('video', {})
                owner_info = data_root.get('response', {}).get('owner', {})
            else:
                video_info = data_root.get('video', {})
                owner_info = data_root.get('owner', {})

            if not video_info:
                raise KeyError("JSON内に動画データが見つかりませんでした。")

            count_info = video_info.get('count', {})
            date_time = video_info.get('registeredAt')
            thumbnail_info = video_info.get('thumbnail', {})

            title_base = video_info.get('title', 'タイトル不明')
            title = (title_base[:40] + "…") if len(title_base) > 40 else title_base

            thumbnail_url = thumbnail_info.get('ogp')

            owner_name_base = owner_info.get('nickname', '投稿者不明')
            owner_name = (owner_name_base[:20] + "…") if len(owner_name_base) > 20 else owner_name_base

            owner_id = owner_info.get('id')
            owner_url = f"https://www.nicovideo.jp/user/{owner_id}" if owner_id else None
            owner_icon_url = owner_info.get('iconUrl')

            description_html = video_info.get('description', '')
            description_plain = BeautifulSoup(description_html, 'html.parser').get_text(separator=" ")
            description_processed = re.sub(r'\s+', ' ', description_plain).strip()
            description = (description_processed[:100] + "…") if len(description_processed) > 100 else description_processed

            view_count = count_info.get('view')
            comment_count = count_info.get('comment')
            mylist_count = count_info.get('mylist')
            like_count = count_info.get('like')

            if not all([thumbnail_url, owner_icon_url]):
                raise KeyError("JSONから必須情報を抽出できませんでした。")

            embed = discord.Embed(
                title=title,
                description=description,
                url=video_url,
                color=discord.Color.dark_grey(),
                timestamp=datetime.datetime.fromisoformat(date_time) if date_time else discord.utils.utcnow()
            )
            embed.set_image(url=thumbnail_url)
            
            footer_text = f"👁️{format_count_jp(view_count)} ♥️{format_count_jp(like_count)} 💬{format_count_jp(comment_count)} 📁{format_count_jp(mylist_count)}"
            embed.set_footer(text=footer_text)

            embed.set_author(name=owner_name, icon_url=owner_icon_url, url=owner_url)

            bot_reply_message = await message.reply(embed=embed, mention_author=False)
            
            await bot_reply_message.add_reaction("🗑️")

            def check(reaction, user):
                return (
                    user != client.user and                               # リアクションしたのがBot自身ではない
                    reaction.message.id == bot_reply_message.id and       # 対象のメッセージである
                    str(reaction.emoji) == '🗑️'                          # 絵文字がゴミ箱である
                )

            try:
                await client.wait_for('reaction_add', timeout=300.0, check=check)
                await bot_reply_message.delete()
            except asyncio.TimeoutError:
                await bot_reply_message.clear_reaction("🗑️")

        except aiohttp.ClientResponseError as e:
            print(f"HTTPリクエストエラー: Status {e.status}, Message {e.message}, URL: {video_url}")
            await message.reply(f"動画情報の取得に失敗しました。(Status: {e.status})", delete_after=10, mention_author=False)
        except (KeyError, AttributeError, ValueError, json.JSONDecodeError) as e:
            print(f"HTML/JSONの解析エラー: {e}, URL: {video_url}")
            await message.reply("動画ページの解析に失敗しました。", delete_after=10, mention_author=False)
        except Exception as e:
            print(f"予期せぬエラー: {e}, URL: {video_url}")
            if bot_reply_message:
                await bot_reply_message.reply("予期せぬエラーが発生しました。", delete_after=10, mention_author=False)
            else:
                await message.reply("予期せぬエラーが発生しました。", delete_after=10, mention_author=False)

@client.event
async def on_close():
    await client.session.close()

client.run(BOT_TOKEN)