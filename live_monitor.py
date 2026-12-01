"""Optional in-app camera preview and canonical 3D head-pose renderer."""
import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget
from eye_tracker import paths
from eye_tracker.vision.backends.face_geometry import load_face_geometry
from eye_tracker.vision.backends.facemesh_backend import camera_matrix
from fusion import direction
from i18n import tr


def preview_image(frame, packet):
    canvas = frame.copy()
    if packet is not None:
        rotation,translation = packet['rotation'],packet['translation']
        camera = camera_matrix(frame.shape[1],frame.shape[0])
        origin = translation.ravel()
        vectors = [(rotation@np.array([0.,0.,-1.]),(80,230,100)),
                   (direction(packet['fused_angles']),(40,210,255))]
        if packet['eye_angles'] is not None:
            vectors.append((direction(packet['eye_angles']),(240,130,200)))
        for vector,color in vectors:
            points = np.array([origin,origin+vector*10])
            projected = cv2.projectPoints(points,np.zeros(3),np.zeros(3),camera,None)[0][:,0]
            cv2.arrowedLine(canvas,tuple(np.rint(projected[0]).astype(int)),
                tuple(np.rint(projected[1]).astype(int)),color,3,tipLength=.15)
    rgb = cv2.cvtColor(canvas,cv2.COLOR_BGR2RGB)
    return QImage(rgb.data,rgb.shape[1],rgb.shape[0],rgb.strides[0],QImage.Format.Format_RGB888).copy()


class LiveMonitor(QWidget):
    def __init__(self):
        super().__init__()
        geometry = load_face_geometry(paths.model_path('geometry_pipeline_metadata_landmarks.binarypb'))
        vertices = geometry.vertices*(1.,-1.,-1.)
        self.vertices = vertices-vertices.mean(axis=0)
        self.packet = None
        self.image = None
        self.setMinimumSize(480,650)

    def set_packet(self, packet):
        self.image = packet.get('image')
        self.packet = packet.get('pose')
        self.update()

    def clear(self):
        self.packet = self.image = None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor('#111923'))
        p.setPen(QColor('#e5edf5'))
        p.drawText(16,25,tr('LIVE · 카메라 기준 / 좌우 반전 없음'))
        upper = QRectF(12,38,self.width()-24,self.height()*.38)
        if self.image is not None:
            scaled = self.image.size().scaled(upper.size().toSize(),Qt.AspectRatioMode.KeepAspectRatio)
            target = QRectF(upper.center().x()-scaled.width()/2,upper.top(),scaled.width(),scaled.height())
            p.drawImage(target,self.image)
        else:
            p.drawText(upper,Qt.AlignmentFlag.AlignCenter,tr('카메라 입력 대기'))
        top = upper.bottom()+28
        p.drawText(16,int(top),tr('3D 표준 얼굴 모델 · 추정 자세 (사선 시점)'))
        if self.packet is None:
            p.drawText(16,int(top+40),tr('얼굴 추적 없음 / 카메라를 시작하세요.'))
            return
        packet = self.packet
        view = cv2.Rodrigues(np.array([.22,-.55,0.]))[0]
        center = np.array([self.width()/2, top+145])
        def project(points):
            v = np.asarray(points)@view.T
            return center+v[:,:2]*700/(v[:,2:3]+42)
        def line3(a,b,color,width=2):
            endpoints = project(np.array([a,b]))
            p.setPen(QPen(QColor(color),width))
            p.drawLine(QPointF(*endpoints[0]),QPointF(*endpoints[1]))
            return endpoints
        for x in range(-12,13,4):
            line3([x,9,-12],[x,9,12],'#243443',1)
            line3([-12,9,x],[12,9,x],'#243443',1)
        transformed = self.vertices@packet['rotation'].T
        pixels = project(transformed)
        p.setPen(QPen(QColor('#6d94ac'),2))
        for xy in pixels:
            p.drawPoint(QPointF(*xy))
        for ids in ((33,160,158,133,153,144,33),(362,385,387,263,373,380,362),
                    (61,40,0,270,291,321,17,84,61),(168,6,197,4)):
            p.setPen(QPen(QColor('#bdd5e4'),1.4))
            for a,b in zip(ids,ids[1:]):
                p.drawLine(QPointF(*pixels[a]),QPointF(*pixels[b]))
        nose = transformed[4]
        def arrow(vector,color):
            endpoints = line3(nose,nose+vector*9,color,3)
            delta = endpoints[1]-endpoints[0]
            norm = np.linalg.norm(delta)
            if norm > 1:
                unit = delta/norm
                cross = np.array([-unit[1],unit[0]])
                p.setBrush(QColor(color))
                p.drawPolygon(QPolygonF([QPointF(*endpoints[1]),
                    QPointF(*(endpoints[1]-unit*10+cross*4)),
                    QPointF(*(endpoints[1]-unit*10-cross*4))]))
        arrow(packet['rotation']@np.array([0.,0.,-1.]),'#63e485')
        if packet['eye_angles'] is not None:
            arrow(direction(packet['eye_angles']),'#db8bed')
        arrow(direction(packet['fused_angles']),'#ffd451')
        y = self.height()-96
        for color,text in (('#63e485','초록: 얼굴 방향'),('#ffd451','노랑: Kalman 융합 방향'),
                           ('#db8bed',f"보라: 눈 측정 · 사용 {packet['eye_count']}개")):
            p.setPen(QColor(color))
            p.drawText(16,y,tr(text))
            y += 20
        p.setPen(QColor('#e5edf5'))
        yaw,pitch,roll = packet['head_angles']
        p.drawText(16,y,tr(f'얼굴 yaw {yaw:.1f}°  pitch {pitch:.1f}°  roll {roll:.1f}°'))
        p.end()
