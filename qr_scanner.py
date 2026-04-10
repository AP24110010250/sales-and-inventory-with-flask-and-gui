import cv2
import numpy as np

class QRScanError(Exception):
    pass

def decode_qr_from_upload(file):
    try:
        # Read image file
        file_bytes = np.frombuffer(file.read(), np.uint8)
        image = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)

        if image is None:
            raise QRScanError("Invalid image uploaded")

        # QR detector
        detector = cv2.QRCodeDetector()
        data, bbox, _ = detector.detectAndDecode(image)

        if not data:
            raise QRScanError("No QR code detected")

        return data.strip()

    except Exception as e:
        raise QRScanError(str(e))