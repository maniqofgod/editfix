import os
from PIL import Image, ImageDraw, ImageFont

def create_thumbnail(base_image_path: str, text: str, output_path: str, font_path: str = None, font_size: int = 60):
    """
    Creates a thumbnail by overlaying text on a base image.

    Args:
        base_image_path (str): Path to the base image (e.g., a video frame).
        text (str): The text to overlay on the thumbnail.
        output_path (str): Path to save the generated thumbnail.
        font_path (str, optional): Path to a .ttf font file. Defaults to None.
        font_size (int, optional): Font size. Defaults to 60.
    """
    try:
        # Open the base image
        with Image.open(base_image_path).convert("RGBA") as base:
            txt_layer = Image.new("RGBA", base.size, (255, 255, 255, 0))
            draw = ImageDraw.Draw(txt_layer)

            # Load font
            if font_path and os.path.exists(font_path):
                font = ImageFont.truetype(font_path, font_size)
            else:
                try:
                    font = ImageFont.truetype("arial.ttf", font_size)
                except IOError:
                    font = ImageFont.load_default()

            # Simple text positioning (bottom center)
            text_bbox = draw.textbbox((0, 0), text, font=font)
            text_width = text_bbox[2] - text_bbox[0]
            text_height = text_bbox[3] - text_bbox[1]
            
            img_width, img_height = base.size
            x = (img_width - text_width) / 2
            y = img_height - text_height - (img_height * 0.1) # 10% from bottom

            # Add a semi-transparent background for the text for readability
            bg_rect_coords = [
                (x - 20, y - 10),
                (x + text_width + 20, y + text_height + 10)
            ]
            draw.rectangle(bg_rect_coords, fill=(0, 0, 0, 150))

            # Draw the text
            draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))

            # Composite the text layer onto the base image
            out = Image.alpha_composite(base, txt_layer)

            # Save the final image
            out.convert("RGB").save(output_path, "JPEG", quality=90)
            
            return output_path

    except Exception as e:
        print(f"Error creating thumbnail: {e}")
        return None

if __name__ == '__main__':
    # Example usage for testing
    # Create a dummy image and font path for testing
    if not os.path.exists('test_assets'):
        os.makedirs('test_assets')
    
    dummy_img_path = 'test_assets/dummy_frame.png'
    try:
        img = Image.new('RGB', (1280, 720), color = 'red')
        img.save(dummy_img_path)
    except Exception as e:
        print(f"Could not create dummy image: {e}")

    # Assuming a system font is available or place one like 'arial.ttf' in the root
    # For this test, we'll rely on system Arial or default.
    
    if os.path.exists(dummy_img_path):
        print("Generating test thumbnail...")
        generated_path = create_thumbnail(
            base_image_path=dummy_img_path,
            text="INI JUDUL YANG MENARIK!",
            output_path='test_assets/generated_thumbnail.jpg'
        )
        if generated_path:
            print(f"Test thumbnail saved to: {generated_path}")
        else:
            print("Test thumbnail generation failed.")
