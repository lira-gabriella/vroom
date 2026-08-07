

import time
import cv2
import board
import busio
import digitalio
import adafruit_rfm9x
from picamera2 import Picamera2

radar_sensor = digitalio.DigitalInOut(board.D17)
radar_sensor.direction = digitalio.Direction.INPUT
radar_sensor.pull = digitalio.Pull.DOWN  

SPI_BUS = busio.SPI(board.SCK, board.MOSI, board.MISO)
CS = digitalio.DigitalInOut(board.D22) 
RESET = digitalio.DigitalInOut(board.D25) 

LORA_FREQUENCY = 433.0
rfm9x = adafruit_rfm9x.RFM9x(SPI_BUS, CS, RESET, LORA_FREQUENCY)
rfm9x.tx_power = 23 
rfm9x.sync_word = 0x12          
rfm9x.preamble_length = 8      
rfm9x.signal_bandwidth = 125000 
rfm9x.spreading_factor = 7      
rfm9x.coding_rate = 5           

# CRITICAL TRANSMITTER FIX FOR C++ ESP32 RECEIVERS:
# We strip off Adafruit's high-level network header bytes (To, From, ID, Flags).
# This drops the transmission to a raw text format that standard C++ can parse.
rfm9x.node = 0x00
rfm9x.destination = 0x00
rfm9x.identifier = 0x00
rfm9x.flags = 0x00

print("Connecting directly to IMX219 sensor via native Picamera2 core...")
try:
    picam = Picamera2()
    picam.configure(picam.create_video_configuration(main={"size": (640, 480)}))
    picam.start()
    print(" -> Native hardware tracking pipe connected successfully!")
except Exception as e:
    print(f"\n[!] Critical Hardware Error: Unable to bind sensor engine: {e}")
    exit()

print(" Field Node Synchronization Armed and Live...")
last_heartbeat = 0
reference_frame = None

try:
    while True:
        current_time = time.time()
        motion_detected = radar_sensor.value
        
        if motion_detected or (current_time - last_heartbeat > 10):
            if motion_detected:
                print("\n Motion detected by Radar! Checking visual changes...")
            else:
                print("\n Sending routine heartbeat synchronization packet...")
            
            frame = picam.capture_array()
            people_count = 0
            
            if frame is not None:
                gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
                gray = cv2.GaussianBlur(gray, (21, 21), 0)
                
                if reference_frame is None:
                    reference_frame = gray
                    print(" System Base Reference Frame Calibrated and Stored.")
                    frame_delta = cv2.absdiff(gray, gray)
                else:
                    frame_delta = cv2.absdiff(reference_frame, gray)
                
                thresh = cv2.threshold(frame_delta, 25, 255, cv2.THRESH_BINARY)[1]
                thresh = cv2.dilate(thresh, None, iterations=2)
                
                contours, _ = cv2.findContours(thresh.copy(), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                
                for contour in contours:
                    if cv2.contourArea(contour) < 2000:
                        continue
                    people_count += 1
                
                print(f"Analysis Complete: System detects {people_count} dynamic target(s).")
                cv2.addWeighted(reference_frame, 0.95, gray, 0.05, 0, dst=reference_frame)
                
            else:
                print(" Warning: Hardware processing engine did not return a frame format block.")
            
            payload_str = f"PEOPLE:{people_count},RADAR:{1 if motion_detected else 0},BATT:0.0"
            print(f" Broadcasting Radio Wave: {payload_str}")
            
            payload_bytes = payload_str.encode('ascii', errors='replace')
            rfm9x.send(payload_bytes)
                
            last_heartbeat = time.time()
            time.sleep(1.0)
            
        time.sleep(0.1)

except KeyboardInterrupt:
    print("\n Shutting down Field Node...")
finally:
    try:
        picam.stop()
        picam.close()
    except:
        pass
    try:
        radar_sensor.deinit()
        print(" GPIO pins safely un-claimed.")
    except:
        pass
