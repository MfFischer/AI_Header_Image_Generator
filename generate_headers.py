#!/usr/bin/env python3
"""
AI Blog Header Image Generator - Standalone Script
Author: Maria Fe Fischer

This script automatically generates header images for blog titles using multiple AI providers:
- Flash Banana (primary - fast & cheap)
- Google Gemini (high quality fallback)
- OpenAI DALL-E (creative fallback)
- Hugging Face (free tier fallback)
- Pollinations.ai (free, no API key fallback)

Smart Fallback Logic:
- Tries PAID providers first (best quality) if API keys are configured
- Falls back to FREE providers if no API keys detected
- Works out-of-the-box with zero setup (uses Pollinations.ai)

Features:
- Batch processing of multiple blog titles
- Parallel generation for speed
- Automatic retry logic with intelligent fallback
- Export to multiple formats (PNG, JPG, WebP)
- Metadata embedding (title, generation date, AI model used)
- Cost tracking and reporting
"""

import os
import sys
import json
import time
import base64
import asyncio
import argparse
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, asdict

try:
    import requests
    from PIL import Image, PngImagePlugin
    from io import BytesIO
except ImportError:
    print("❌ Missing dependencies. Install with: pip install requests pillow")
    sys.exit(1)


@dataclass
class GenerationResult:
    """Result of image generation for a blog title"""
    title: str
    success: bool
    image_path: Optional[str] = None
    provider: Optional[str] = None
    generation_time: Optional[float] = None
    error: Optional[str] = None
    cost_estimate: Optional[float] = None


class AIImageGenerator:
    """Multi-provider AI image generator with fallback support"""

    def __init__(self, config: Dict[str, str]):
        self.config = config
        self.flash_banana_api_key = config.get('FLASH_BANANA_API_KEY')
        self.gemini_api_key = config.get('GEMINI_API_KEY')
        self.openai_api_key = config.get('OPENAI_API_KEY')
        self.huggingface_api_key = config.get('HUGGINGFACE_API_KEY')
        
    def generate_with_flash_banana(self, title: str) -> Tuple[bytes, float]:
        """Generate image using Flash Banana API"""
        if not self.flash_banana_api_key:
            raise ValueError("Flash Banana API key not configured")
        
        prompt = self._create_prompt(title)
        
        # Flash Banana API endpoint (using their fast generation service)
        url = "https://api.banana.dev/v1/flash/generate"
        
        headers = {
            "Authorization": f"Bearer {self.flash_banana_api_key}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "prompt": prompt,
            "width": 1920,
            "height": 1080,
            "num_inference_steps": 4,  # Flash mode for speed
            "guidance_scale": 1.0,
            "output_format": "jpeg"
        }
        
        start_time = time.time()
        response = requests.post(url, json=payload, headers=headers, timeout=60)
        response.raise_for_status()
        
        result = response.json()
        generation_time = time.time() - start_time
        
        # Flash Banana returns base64 encoded image
        image_data = base64.b64decode(result['image'])
        
        return image_data, generation_time
    
    def generate_with_gemini(self, title: str) -> Tuple[bytes, float]:
        """Generate image using Google Gemini Imagen API"""
        if not self.gemini_api_key:
            raise ValueError("Gemini API key not configured")

        prompt = self._create_prompt(title)

        # Use the correct Imagen 4 endpoint with :predict method
        url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-4.0-generate-001:predict"

        headers = {
            "Content-Type": "application/json"
        }

        params = {
            "key": self.gemini_api_key
        }

        # Correct payload format for Imagen API
        payload = {
            "instances": [{
                "prompt": prompt
            }],
            "parameters": {
                "sampleCount": 1,
                "aspectRatio": "16:9",
                "safetyFilterLevel": "block_some",
                "personGeneration": "allow_adult"
            }
        }

        start_time = time.time()
        response = requests.post(url, json=payload, headers=headers, params=params, timeout=90)
        response.raise_for_status()

        result = response.json()
        generation_time = time.time() - start_time

        # Imagen returns base64 encoded image in predictions
        if 'predictions' in result and len(result['predictions']) > 0:
            # The image is in bytesBase64Encoded field
            image_b64 = result['predictions'][0]['bytesBase64Encoded']
            image_data = base64.b64decode(image_b64)
        else:
            raise Exception(f"Unexpected response format: {result}")

        return image_data, generation_time
    
    def generate_with_openai(self, title: str) -> Tuple[bytes, float]:
        """Generate image using OpenAI DALL-E API"""
        if not self.openai_api_key:
            raise ValueError("OpenAI API key not configured")

        prompt = self._create_prompt(title)

        url = "https://api.openai.com/v1/images/generations"

        headers = {
            "Authorization": f"Bearer {self.openai_api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": "dall-e-3",
            "prompt": prompt,
            "size": "1792x1024",
            "quality": "standard",
            "n": 1
        }

        start_time = time.time()
        response = requests.post(url, json=payload, headers=headers, timeout=120)
        response.raise_for_status()

        result = response.json()
        generation_time = time.time() - start_time

        # Download image from URL
        image_url = result['data'][0]['url']
        image_response = requests.get(image_url, timeout=30)
        image_response.raise_for_status()

        return image_response.content, generation_time

    def generate_with_pollinations(self, title: str) -> Tuple[bytes, float]:
        """Generate image using Pollinations.ai (FREE, no API key needed!)"""
        prompt = self._create_prompt(title)

        # Pollinations.ai free API - no authentication required!
        # URL format: https://image.pollinations.ai/prompt/{encoded_prompt}
        import urllib.parse
        encoded_prompt = urllib.parse.quote(prompt)

        url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"

        # Add parameters for better quality
        params = {
            "width": 1920,
            "height": 1080,
            "seed": hash(title) % 1000000,  # Consistent seed for same title
            "nologo": "true",
            "enhance": "true"
        }

        start_time = time.time()
        response = requests.get(url, params=params, timeout=60)
        response.raise_for_status()

        generation_time = time.time() - start_time

        return response.content, generation_time

    def generate_with_huggingface(self, title: str) -> Tuple[bytes, float]:
        """Generate image using Hugging Face Inference API (FREE tier available)"""
        if not self.huggingface_api_key:
            raise ValueError("Hugging Face API key not configured")

        prompt = self._create_prompt(title)

        # Using Stable Diffusion XL on Hugging Face
        url = "https://api-inference.huggingface.co/models/stabilityai/stable-diffusion-xl-base-1.0"

        headers = {
            "Authorization": f"Bearer {self.huggingface_api_key}"
        }

        payload = {
            "inputs": prompt,
            "parameters": {
                "width": 1024,
                "height": 576,  # 16:9 aspect ratio
                "num_inference_steps": 30
            }
        }

        start_time = time.time()
        response = requests.post(url, json=payload, headers=headers, timeout=120)
        response.raise_for_status()

        generation_time = time.time() - start_time

        # Hugging Face returns image bytes directly
        return response.content, generation_time
    
    def _create_prompt(self, title: str) -> str:
        """Create optimized prompt for blog header image"""
        return (
            f"Professional blog header image for article titled: '{title}'. "
            f"Modern, vibrant, abstract design with cinematic lighting. "
            f"High quality, 16:9 aspect ratio, no text or words. "
            f"Suitable for healthcare/medical blog if relevant to topic."
        )
    
    def generate(self, title: str, provider: str = "auto") -> Tuple[bytes, str, float]:
        """
        Generate image with automatic fallback
        Returns: (image_data, provider_used, generation_time)
        """
        providers = {
            "pollinations": self.generate_with_pollinations,  # FREE, no API key!
            "huggingface": self.generate_with_huggingface,
            "flash_banana": self.generate_with_flash_banana,
            "gemini": self.generate_with_gemini,
            "openai": self.generate_with_openai
        }

        if provider != "auto" and provider in providers:
            try:
                image_data, gen_time = providers[provider](title)
                return image_data, provider, gen_time
            except Exception as e:
                raise Exception(f"Failed with {provider}: {str(e)}")

        # Auto mode: try providers in order of preference (BEST QUALITY FIRST!)
        # Priority: Flash Banana (fast+cheap) → Gemini (quality) → OpenAI (creative) → HuggingFace (free) → Pollinations (free fallback)
        order = ["flash_banana", "gemini", "openai", "huggingface", "pollinations"]
        last_error = None

        for prov in order:
            if prov in providers:
                # Skip providers that need API keys if not configured
                if prov in ["huggingface", "flash_banana", "gemini", "openai"] and not self._has_api_key(prov):
                    continue

                try:
                    print(f"  🔄 Trying {prov}...")
                    image_data, gen_time = providers[prov](title)
                    return image_data, prov, gen_time
                except Exception as e:
                    last_error = e
                    print(f"  ⚠️  {prov} failed: {str(e)}")
                    continue

        raise Exception(f"All providers failed. Last error: {last_error}")
    
    def _has_api_key(self, provider: str) -> bool:
        """Check if API key is configured for provider"""
        keys = {
            "pollinations": True,  # No API key needed!
            "huggingface": self.huggingface_api_key,
            "flash_banana": self.flash_banana_api_key,
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key
        }
        return bool(keys.get(provider))


def save_image_with_metadata(
    image_data: bytes,
    output_path: Path,
    title: str,
    provider: str,
    generation_time: float
) -> None:
    """Save image with embedded metadata"""
    img = Image.open(BytesIO(image_data))
    
    # Create metadata
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Title", title)
    metadata.add_text("Generator", f"AI ({provider})")
    metadata.add_text("GenerationTime", f"{generation_time:.2f}s")
    metadata.add_text("CreatedAt", datetime.now().isoformat())
    metadata.add_text("Author", "Maria Fe Fischer")
    
    # Save with metadata
    if output_path.suffix.lower() == '.png':
        img.save(output_path, "PNG", pnginfo=metadata, optimize=True)
    else:
        img.save(output_path, quality=95, optimize=True)
    
    print(f"  ✅ Saved: {output_path.name} ({img.size[0]}x{img.size[1]})")


def generate_single_image(
    title: str,
    generator: AIImageGenerator,
    output_dir: Path,
    provider: str,
    format: str
) -> GenerationResult:
    """Generate a single blog header image"""
    print(f"\n📝 Generating: {title}")
    
    try:
        # Generate image
        image_data, used_provider, gen_time = generator.generate(title, provider)
        
        # Create safe filename
        safe_title = "".join(c if c.isalnum() or c in (' ', '-', '_') else '_' for c in title)
        safe_title = safe_title.replace(' ', '_')[:50]
        filename = f"{safe_title}.{format}"
        output_path = output_dir / filename
        
        # Save with metadata
        save_image_with_metadata(image_data, output_path, title, used_provider, gen_time)
        
        # Estimate cost (rough estimates)
        cost_map = {
            "pollinations": 0.0,      # FREE!
            "huggingface": 0.0,       # FREE tier
            "flash_banana": 0.001,
            "gemini": 0.04,
            "openai": 0.04
        }
        cost = cost_map.get(used_provider, 0.0)
        
        return GenerationResult(
            title=title,
            success=True,
            image_path=str(output_path),
            provider=used_provider,
            generation_time=gen_time,
            cost_estimate=cost
        )
        
    except Exception as e:
        print(f"  ❌ Failed: {str(e)}")
        return GenerationResult(
            title=title,
            success=False,
            error=str(e)
        )


def main():
    parser = argparse.ArgumentParser(
        description="Generate AI blog header images with multiple provider support"
    )
    parser.add_argument(
        "--titles",
        nargs="+",
        help="Blog titles to generate images for"
    )
    parser.add_argument(
        "--titles-file",
        type=Path,
        help="JSON file containing blog titles"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Output directory for generated images"
    )
    parser.add_argument(
        "--provider",
        choices=["auto", "pollinations", "huggingface", "flash_banana", "gemini", "openai"],
        default="auto",
        help="AI provider to use (auto = try all with fallback, pollinations = FREE no API key needed!)"
    )
    parser.add_argument(
        "--format",
        choices=["jpg", "png", "webp"],
        default="jpg",
        help="Output image format"
    )
    parser.add_argument(
        "--parallel",
        type=int,
        default=3,
        help="Number of parallel generations"
    )
    
    args = parser.parse_args()
    
    # Load configuration from environment
    config = {
        'HUGGINGFACE_API_KEY': os.getenv('HUGGINGFACE_API_KEY'),
        'FLASH_BANANA_API_KEY': os.getenv('FLASH_BANANA_API_KEY'),
        'GEMINI_API_KEY': os.getenv('GEMINI_API_KEY'),
        'OPENAI_API_KEY': os.getenv('OPENAI_API_KEY')
    }
    
    # Determine blog titles
    if args.titles:
        blog_titles = args.titles
    elif args.titles_file and args.titles_file.exists():
        with open(args.titles_file) as f:
            data = json.load(f)
            blog_titles = data if isinstance(data, list) else data.get('titles', [])
    else:
        # Default 10 blog titles for the challenge
        blog_titles = [
            "Unlocking the Power of AI: A Beginner's Guide",
            "10 Healthy Habits for a More Productive Life",
            "The Future of Remote Work: Trends and Predictions",
            "A Deep Dive into Sustainable Fashion",
            "Mastering the Art of Public Speaking",
            "Cryptocurrency 101: Everything You Need to Know",
            "The Ultimate Guide to Traveling on a Budget",
            "How to Build a Personal Brand That Stands Out",
            "Exploring the Wonders of Deep Sea Life",
            "The Psychology of Color in Marketing and Design"
        ]
    
    print(f"\n🎨 AI Blog Header Image Generator")
    print(f"{'=' * 60}")
    print(f"📊 Titles to process: {len(blog_titles)}")
    print(f"🤖 Provider: {args.provider}")
    print(f"📁 Output directory: {args.output_dir}")
    print(f"🖼️  Format: {args.format}")
    print(f"⚡ Parallel workers: {args.parallel}")
    
    # Create output directory
    args.output_dir.mkdir(parents=True, exist_ok=True)
    
    # Initialize generator
    generator = AIImageGenerator(config)
    
    # Generate images in parallel
    start_time = time.time()
    results = []
    
    with ThreadPoolExecutor(max_workers=args.parallel) as executor:
        futures = {
            executor.submit(
                generate_single_image,
                title,
                generator,
                args.output_dir,
                args.provider,
                args.format
            ): title
            for title in blog_titles
        }
        
        for future in as_completed(futures):
            results.append(future.result())
    
    total_time = time.time() - start_time
    
    # Generate report
    print(f"\n{'=' * 60}")
    print(f"📊 GENERATION REPORT")
    print(f"{'=' * 60}")
    
    successful = [r for r in results if r.success]
    failed = [r for r in results if not r.success]
    
    print(f"✅ Successful: {len(successful)}/{len(results)}")
    print(f"❌ Failed: {len(failed)}/{len(results)}")
    print(f"⏱️  Total time: {total_time:.2f}s")
    print(f"⚡ Avg time per image: {total_time/len(results):.2f}s")
    
    if successful:
        total_cost = sum(r.cost_estimate or 0 for r in successful)
        print(f"💰 Estimated cost: ${total_cost:.4f}")
        
        providers_used = {}
        for r in successful:
            providers_used[r.provider] = providers_used.get(r.provider, 0) + 1
        print(f"🤖 Providers used: {dict(providers_used)}")
    
    # Save detailed report
    report_path = args.output_dir / "generation_report.json"
    with open(report_path, 'w') as f:
        json.dump({
            'summary': {
                'total': len(results),
                'successful': len(successful),
                'failed': len(failed),
                'total_time': total_time,
                'avg_time': total_time / len(results)
            },
            'results': [asdict(r) for r in results]
        }, f, indent=2)
    
    print(f"\n📄 Detailed report saved: {report_path}")
    
    if failed:
        print(f"\n⚠️  Failed generations:")
        for r in failed:
            print(f"  - {r.title}: {r.error}")
    
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

