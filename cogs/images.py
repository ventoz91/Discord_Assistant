import discord
from discord.ext import commands, bridge
import logging
import io
import openai
from AIfunc.responses import generate_image, transform_image, analyze_image
from funfunc.image_search import find_image
from chatbotfunc.utils import format_error_message, encode_discord_image, split_message
from chatbotfunc.image_source import NO_IMAGE_MESSAGE, is_image, last_channel_image, read_attachment
from chatbotfunc.model_settings import ASPECTS, get_image_quality, get_image_size

logger = logging.getLogger("bot.images")


def _shorten(text: str, limit: int = 1500) -> str:
    """Keep echoed prompts inside Discord's 2000-character message limit."""
    return text if len(text) <= limit else text[:limit] + "…"


class ImagesCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ── Shared logic ──────────────────────────────────────────────────────────

    async def _generate_impl(self, ctx, prompt: str, aspect: str | None = None):
        await ctx.defer()
        size = ASPECTS.get(aspect) or get_image_size()
        try:
            image_bytes = await generate_image(prompt, size=size)
            if isinstance(image_bytes, str):
                await ctx.respond(f"Could not generate image: {image_bytes}")
                return
            if not image_bytes:
                raise ValueError("Failed to generate an image.")
            quality = get_image_quality()
            await ctx.respond(
                f"Generated Image -- generation isn't free, keep that in mind (current settings: {size}, {quality} quality)\nPrompt: {_shorten(prompt)}",
                file=discord.File(fp=io.BytesIO(image_bytes), filename="image.png"),
            )
        except openai.BadRequestError as e:
            logger.warning("image request rejected by OpenAI: %s", e)
            await ctx.respond(f"Request rejected: {e}")
        except Exception as e:
            logger.exception("generate failed")
            msg = format_error_message(e)
            await ctx.respond(msg)

    async def _image_impl(self, ctx, query: str):
        await ctx.defer()
        try:
            image_url = await find_image(query)
            if not image_url:
                await ctx.respond("Sorry, no images found.")
                return
            await ctx.respond(image_url)
            base64_image = await encode_discord_image(image_url)
            if not base64_image:
                return  # the link is posted; there's just nothing to say about it
            description = await analyze_image(
                base64_image, "Describe this image.",
                [{"role": "user", "content": query}],
                self.bot.chatgpt_behaviour,
            )
            for chunk in split_message(description):
                await ctx.channel.send(chunk)
        except Exception:
            logger.exception("image search failed")
            await ctx.respond("Image search failed. Try again in a bit.")

    # ── Prefix + slash bridge commands ────────────────────────────────────────

    @bridge.bridge_command(name="image", description="Search the web for an image and describe it")
    async def image_cmd(self, ctx, *, query: str):
        await self._image_impl(ctx, query)

    # ── Generate: prefix takes a leading --landscape/--portrait/--square flag,
    #    slash an explicit aspect option ──────────────────────────────────────

    @commands.command(name="generate")
    async def generate_prefix(self, ctx, *, prompt: str):
        aspect = None
        first, _, rest = prompt.partition(" ")
        if first.startswith("--") and first[2:].lower() in ASPECTS and rest.strip():
            aspect, prompt = first[2:].lower(), rest.strip()
        async with ctx.typing():
            await self._generate_impl(ctx, prompt, aspect)

    @discord.slash_command(name="generate", description="Generate an image with AI")
    async def generate_slash(self, ctx,
        prompt: discord.Option(str, "What to draw"),
        aspect: discord.Option(str, "Image shape (default: the /model size setting)",
                               choices=list(ASPECTS), required=False) = None):
        await self._generate_impl(ctx, prompt, aspect)

    # ── Transform: an attached image if there is one, else the newest image in
    #    the channel (separate commands because attachments arrive differently) ──

    async def _transform_impl(self, ctx, instructions: str, attachment=None):
        try:
            if attachment is None:
                image_bytes = await last_channel_image(ctx.channel)
                problem = NO_IMAGE_MESSAGE
            else:
                image_bytes = await read_attachment(attachment)
                problem = f"I couldn't open `{attachment.filename}` as an image."
            if not image_bytes:
                await ctx.respond(problem)
                return
            result = await transform_image(image_bytes, instructions)
            if not isinstance(result, bytes):
                await ctx.respond(f"Could not transform image: {result or 'something went wrong, try again.'}"[:2000])
                return
            await ctx.respond(
                f"Transformed Image:\nInstructions: {_shorten(instructions)}",
                file=discord.File(fp=io.BytesIO(result), filename="transformed_image.png"),
            )
        except Exception as e:
            logger.exception("transform failed")
            await ctx.respond(f"An error occurred during the transformation: {format_error_message(e)}"[:2000])

    @commands.command(name="transform")
    async def transform_prefix(self, ctx, *, instructions: str):
        attachments = ctx.message.attachments
        attachment = next((a for a in attachments if is_image(a)), attachments[0] if attachments else None)
        async with ctx.typing():
            await self._transform_impl(ctx, instructions, attachment)

    @discord.slash_command(name="transform", description="Edit the last image in this channel, or one you attach")
    async def transform_slash(self, ctx,
        instructions: discord.Option(str, "What to do to the image"),
        attachment: discord.Option(discord.Attachment, "Use this image instead of the last one in the channel",
                                   required=False) = None):
        await ctx.defer()
        await self._transform_impl(ctx, instructions, attachment)


def setup(bot):
    bot.add_cog(ImagesCog(bot))
